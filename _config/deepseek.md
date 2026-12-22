# DeepSeek Runtime Conventions

- **Default API Base URL**: `https://api.deepseek.com` (OpenAI-compatible Chat Completions API)
- **Default Model**: `deepseek-chat`
- **Authentication**: Loaded from `DEEPSEEK_API_KEY` in `.env`
- **Context Discipline**: Keep per-stage prompts concise and scoped exclusively to the files declared in the active stage's `CONTEXT.md`.
- **Structured Outputs**: Stages with `output_format: json` invoke DeepSeek with `response_format={"type": "json_object"}` and validate output invariants before writing Layer 4 artifacts.
