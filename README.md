The voice AI agent is an EBT application assistant that helps you get your EBT documents in order. It listens on your microphone and replies out loud, powered by an LLM through [OpenRouter](https://openrouter.ai) (a free model by default). The front-end is built using streamlit and you can try it here https://tinyurl.com/ebtassistant

## Setup

1. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
2. Get an OpenRouter API key at https://openrouter.ai/keys, then add it to a
   `.env` file in this folder (copy `.env.example` to `.env`):
   ```
   OPENROUTER_API_KEY=your-key-here
   ```
   The default model is `openrouter/free`, which sends each request to a randomly chosen
   free model (no credits needed, rate-limited). To use
   another model from https://openrouter.ai/models, also set `OPENROUTER_MODEL`, e.g.
   `OPENROUTER_MODEL=meta-llama/llama-3.3-70b-instruct` (needs OpenRouter credits).
   The `.env` file is gitignored, so your key won't be committed. (You can also
   set `OPENROUTER_API_KEY` as a normal environment variable instead. On Streamlit
   Community Cloud, add it under the app's Settings → Secrets.)
3. Run it:
   ```
   python voice_agent.py
   ```

Say "quit" or "exit" to stop, or "change instructions" to update the agent at runtime.

## Run the frontend

Do not run `python app.py`.

Run the Streamlit frontend with:

```bash
python -m streamlit run app.py
