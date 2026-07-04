from app.conf.app_config import app_config


def test_app_config_exposes_preflight_model_settings():
    assert app_config.preflight.enable_semantic is True
    assert app_config.preflight.local_model_name == "preflight-qwen2.5:0.5b"
    assert app_config.preflight.local_base_url == "http://127.0.0.1:11434"
    assert app_config.preflight.fallback_model_name == "qwen-plus"
    assert app_config.preflight.confidence_threshold == 0.75
