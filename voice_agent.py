"""
Voice AI Agent
==============
Speak to an LLM through OpenRouter, get spoken responses back.
Uses:
  - SpeechRecognition  (mic → text)
  - pyttsx3            (text → speech, offline, no API key)
  - openai             (OpenAI-compatible client, pointed at OpenRouter)

Install:
    pip install openai speechrecognition pyttsx3 pyaudio

Set your OpenRouter API key (https://openrouter.ai/keys):
    export OPENROUTER_API_KEY=...      # macOS / Linux
    setx OPENROUTER_API_KEY "..."      # Windows

On macOS you may need:  brew install portaudio
On Linux:               sudo apt install portaudio19-dev python3-pyaudio espeak
"""

import io
import os
import re
import sys

import openai
from openai import OpenAI
from dotenv import load_dotenv
import speech_recognition as sr

try:
    import pyttsx3
    _TTS_AVAILABLE = True
except ImportError:
    _TTS_AVAILABLE = False

# Load OPENROUTER_API_KEY (and any other vars) from a local .env file, if present.
load_dotenv()

# ─── Configuration ────────────────────────────────────────────────────────────

AGENT_INSTRUCTIONS = """
You are an EBT application assistant helping clients apply for food assistance benefits.
Keep every reply under 3 sentences — responses will be spoken aloud.
Never use bullet points, markdown, or special characters.
Speak naturally, like a conversation.
Do not ask for or repeat back sensitive personal information such as Social Security numbers, bank account details, or passwords.
If user asks to switch language, please return responses in that language.
"""

# OpenRouter model. Set OPENROUTER_MODEL to use any model from https://openrouter.ai/models,
# e.g. "meta-llama/llama-3.3-70b-instruct" (needs OpenRouter credits). The default,
# "openrouter/free", routes each request to a randomly chosen free model: no credits needed,
# but rate-limited, answer style can vary between messages, and providers may log prompts.
MODEL         = os.environ.get("OPENROUTER_MODEL", "openrouter/free")
SPEECH_RATE   = 175   # words per minute (pyttsx3)
SPEECH_VOLUME = 1.0   # 0.0 – 1.0

# ─── Setup ────────────────────────────────────────────────────────────────────

client = None
recognizer = sr.Recognizer()

conversation_history = []


def _read_api_key() -> str:
    """
    Read the OpenRouter key on every call, so a changed secret takes effect
    without restarting the app. Checks the environment (.env, or Streamlit
    Cloud's top-level secrets) first, then st.secrets directly.
    """
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if not key:
        try:
            import streamlit as st
            key = st.secrets.get("OPENROUTER_API_KEY", "")
        except Exception:  # not running under Streamlit, or no secrets file
            key = ""
    # Tolerate stray whitespace or quotes pasted around the key.
    return str(key).strip().strip('"').strip("'").strip()


_client_key = None


def get_client() -> OpenAI:
    """
    Create and return the OpenRouter client.

    We do this lazily so voice_agent.py can be safely imported by the
    Streamlit frontend. If the API key is missing, the frontend can show
    a friendly error instead of the whole app exiting during import.
    The client is rebuilt whenever the key changes.
    """
    global client, _client_key

    api_key = _read_api_key()
    if not api_key:
        raise RuntimeError(
            "OPENROUTER_API_KEY is not set. Copy .env.example to .env and add your OpenRouter API key."
        )

    if client is None or api_key != _client_key:
        client = OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            default_headers={"X-Title": "EBT AI Assistant"},  # app name in OpenRouter's usage dashboard
        )
        _client_key = api_key
    return client


def describe_api_error(e: Exception) -> str:
    """A short, user-facing reason for a failed AI request, with any key-like text removed."""
    status = getattr(e, "status_code", None)
    body = getattr(e, "body", None)
    message = ""
    if isinstance(body, dict):
        err = body.get("error", body)
        message = err.get("message", "") if isinstance(err, dict) else str(err)
    message = message or str(e) or type(e).__name__
    message = re.sub(r"sk-or-[A-Za-z0-9-]+", "sk-or-…", message)[:300]
    hints = {
        401: "The OpenRouter key was rejected; check OPENROUTER_API_KEY.",
        402: "This model needs OpenRouter credits; use a free model or add credits.",
        404: "The model in OPENROUTER_MODEL wasn't found.",
        429: "The model is busy or rate-limited; try again in a minute.",
    }
    prefix = f"{status}: " if status else f"{type(e).__name__}: "
    return prefix + message + (f" ({hints[status]})" if status in hints else "")


def reset_conversation() -> None:
    """Clear the in-memory conversation history."""
    conversation_history.clear()

# ─── Helpers ──────────────────────────────────────────────────────────────────

def speak(text: str) -> None:
    """Convert text to speech and play it (CLI only; not used by the web app)."""
    print(f"\n🤖 Agent: {text}\n")
    if not _TTS_AVAILABLE:
        return
    engine = pyttsx3.init()
    engine.setProperty("rate",   SPEECH_RATE)
    engine.setProperty("volume", SPEECH_VOLUME)
    engine.say(text)
    engine.runAndWait()
    engine.stop()


def listen(timeout: int = 8, phrase_limit: int = 15) -> str | None:
    """
    Record from the default microphone and return transcribed text.
    Returns None if nothing was heard or recognition failed.
    """
    with sr.Microphone() as source:
        print("🎙  Listening…  (speak now)")
        recognizer.adjust_for_ambient_noise(source, duration=0.5)
        try:
            audio = recognizer.listen(
                source,
                timeout=timeout,
                phrase_time_limit=phrase_limit,
            )
        except sr.WaitTimeoutError:
            print("   (no speech detected, try again)")
            return None

    print("   (processing…)")
    try:
        text = recognizer.recognize_google(audio)
        print(f"👤 You: {text}")
        return text
    except sr.UnknownValueError:
        print("   (could not understand audio)")
        return None
    except sr.RequestError as e:
        print(f"   (Google Speech API error: {e})")
        return None

def transcribe_audio_bytes(audio_bytes: bytes) -> str | None:
    """
    Transcribe browser-recorded audio from the Streamlit frontend.

    Streamlit's st.audio_input gives us audio bytes. We wrap those bytes
    in a file-like object and let SpeechRecognition process them as an
    audio file.
    """
    try:
        with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
            audio = recognizer.record(source)

        text = recognizer.recognize_google(audio)
        return text

    except sr.UnknownValueError:
        return None

    except sr.RequestError as e:
        print(f"Google Speech API error: {e}")
        return None

    except Exception as e:
        print(f"Audio transcription error: {e}")
        return None

def chat(user_text: str) -> str:
    """Send user_text to the LLM via OpenRouter and return the assistant reply."""
    llm_client = get_client()

    conversation_history.append({"role": "user", "content": user_text})

    response = llm_client.chat.completions.create(
        model=MODEL,
        max_tokens=512,
        messages=[{"role": "system", "content": AGENT_INSTRUCTIONS.strip()}]
        + conversation_history,
        # Reasoning models (like the default free one) otherwise spend the whole token budget
        # "thinking" and return nothing; short spoken replies don't need it. Ignored by other models.
        extra_body={"reasoning": {"enabled": False}},
    )

    reply = (response.choices[0].message.content or "").strip()
    if not reply:
        conversation_history.pop()  # don't keep a user turn that got no answer
        raise RuntimeError("The AI returned an empty reply. Please try again.")
    conversation_history.append({"role": "assistant", "content": reply})
    return reply


def update_instructions(new_instructions: str) -> None:
    """
    Hot-swap the agent's instructions at runtime.
    Clears conversation history so the new persona starts fresh.
    """
    global AGENT_INSTRUCTIONS
    AGENT_INSTRUCTIONS = new_instructions
    conversation_history.clear()
    print("\n✅ Instructions updated. Conversation reset.\n")


# ─── Main loop ────────────────────────────────────────────────────────────────

def run():
    try:
        get_client()
    except RuntimeError as e:
        print(e)
        sys.exit(1)

    print("=" * 55)
    print("  Voice AI Agent  —  powered by OpenRouter")
    print("=" * 55)
    print("  Say 'quit' or 'exit' to stop.")
    print("  Say 'change instructions' to update the agent.")
    print("  Current instructions:")
    print(AGENT_INSTRUCTIONS.strip())
    print("=" * 55)

    speak(
        "Hello! I'm your EBT application assistant, here to help you apply for food assistance benefits. "
        "Please do not share sensitive personal information such as Social Security numbers, "
        "bank account details, or passwords during our conversation. "
        "You can request to switch language at any time."
        "How can I help you today?"
    )

    while True:
        user_input = listen()

        if user_input is None:
            continue

        lower = user_input.lower().strip()

        # ── Exit commands ──────────────────────────────────────────────────
        if any(lower.startswith(w) for w in ("quit", "exit", "stop", "goodbye")):
            speak("Goodbye! Have a great day.")
            sys.exit(0)

        # ── Update instructions at runtime ─────────────────────────────────
        if "change instructions" in lower or "update instructions" in lower:
            speak("Sure. Please type your new instructions in the terminal.")
            print("\nEnter new instructions (blank line to finish):\n")
            lines = []
            while True:
                line = input()
                if line == "":
                    break
                lines.append(line)
            if lines:
                update_instructions("\n".join(lines))
                speak("Got it. Instructions updated. Let's continue.")
            else:
                speak("No changes made.")
            continue

        # ── Normal conversation ────────────────────────────────────────────
        try:
            reply = chat(user_input)
            speak(reply)
        except openai.APIError as e:
            print(f"   (API error: {e})")
            speak("Sorry, I had trouble reaching the AI. Please try again.")


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Optional: accept instructions as a CLI argument
    # Usage: python voice_agent.py "You are a pirate assistant."
    if len(sys.argv) > 1:
        update_instructions(" ".join(sys.argv[1:]))

    run()