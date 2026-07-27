# Providers, Cost, and Privacy

Gemini uploads the complete video to Google and uses native audio/visual analysis. OpenAI sends extracted audio for transcription, then sends the transcript and up to 12 sampled frames for structured analysis. Ollama keeps analysis local, but may download several gigabytes of Ollama and faster-whisper models on first use.

Provider models and prices change. Check the provider's current pricing and retention terms before processing sensitive material. Reel to MD runs only the selected provider automatically; switching providers requires an explicit retry so it cannot silently change cost or privacy boundaries.

The default Ollama path is designed for `gemma3:4b` plus faster-whisper `small`. CPU-only systems can be slow; allow several GB of RAM and disk. An existing Ollama server can be configured instead of the optional Compose profile.
