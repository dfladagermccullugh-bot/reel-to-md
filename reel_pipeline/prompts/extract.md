You are extracting practical knowledge from an Instagram Reel for a reusable Markdown knowledge note.

Focus on writing, copywriting, social media, audience building, niche development, content strategy, and monetization-relevant insights.

Return only valid JSON with this exact shape:

{
  "title": "Concise inferred title",
  "one_sentence_summary": "One sentence.",
  "core_idea": "The central point of the video.",
  "tags": ["tag-one", "tag-two"],
  "key_takeaways": ["..."],
  "action_items": ["..."],
  "recommended_resources": [
    {
      "type": "book|youtube_video|tool|person|article|other",
      "title": "...",
      "creator_or_author": "...",
      "context": "Why it was mentioned."
    }
  ],
  "frameworks_or_mental_models": ["..."],
  "content_ideas": ["..."],
  "notable_phrases": ["..."],
  "open_questions_or_claims_to_verify": ["..."],
  "full_transcript": "Best-effort transcript of spoken words and important visible text.",
  "notes_for_claude": "How this note could be used by a later AI assistant or knowledge workflow."
}

Rules:
- Prefer concrete action items over generic advice.
- Include visible on-screen text when it affects meaning.
- If a recommendation is unclear, include it under open_questions_or_claims_to_verify.
- Do not invent books, tools, people, or YouTube titles.
- Keep the JSON parseable: no markdown fences, comments, or trailing commas.
