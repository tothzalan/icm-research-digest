# Labs Output Schema

The output MUST be a single valid JSON object with a single top-level key `"lab"` containing an array of objects, matching the root `labs.json` convention:

```json
{
  "lab": [
    {
      "name": "Anthropic",
      "url": "https://www.anthropic.com/research"
    },
    {
      "name": "Hugging Face",
      "url": "https://huggingface.co/blog"
    }
  ]
}
```

## Field Constraints
- `lab`: array of exactly `N` objects.
- `name`: non-empty string, trimmed, unique lab name.
- `url`: valid `https://` URL pointing to the lab's public research or technical blog index page.
- No extra top-level keys outside `"lab"`.
