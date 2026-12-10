import os

os.environ.setdefault("MOCK_MODE", "true")
os.environ.setdefault("PUSH_AUTO_ENABLED", "false")

from app.core.config import Settings
from app.providers.recognition import (
    DeterministicMockRecognitionProvider,
    JevVisionRecognitionProvider,
    OpenAIVisionRecognitionProvider,
    get_recognition_provider,
)


def test_resolved_vision_provider_auto_and_jev() -> None:
    jev = Settings(
        openai_api_key=None,
        typesafe_api_key="tsk_test",
        vision_provider="auto",
        force_mock_vision=False,
    )
    assert jev.resolved_vision_provider == "jev"
    assert isinstance(get_recognition_provider(jev), JevVisionRecognitionProvider)

    openai = Settings(
        openai_api_key="sk-test",
        typesafe_api_key="tsk_test",
        vision_provider="auto",
        force_mock_vision=False,
    )
    assert openai.resolved_vision_provider == "openai"
    assert isinstance(get_recognition_provider(openai), OpenAIVisionRecognitionProvider)

    forced = Settings(
        openai_api_key="sk-test",
        typesafe_api_key="tsk_test",
        vision_provider="jev",
        force_mock_vision=False,
    )
    assert forced.resolved_vision_provider == "jev"

    mock = Settings(vision_provider="mock", force_mock_vision=False)
    assert isinstance(get_recognition_provider(mock), DeterministicMockRecognitionProvider)
