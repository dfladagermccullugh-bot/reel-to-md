from reel_pipeline.schemas import Extraction


def test_extraction_schema_defaults_and_round_trip():
    extraction = Extraction.model_validate(
        {
            "title": "A Reel",
            "one_sentence_summary": "Summary.",
            "recommended_resources": [{"type": "tool", "title": "Example"}],
        }
    )
    assert extraction.title == "A Reel"
    assert extraction.recommended_resources[0].type == "tool"
    assert "full_transcript" in Extraction.model_json_schema()["properties"]
