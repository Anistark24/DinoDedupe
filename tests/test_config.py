import pytest

from dinodedupe import config


def test_defaults():
    s = config.resolve()
    assert (s.model, s.threshold, s.image_size, s.resize_mode) == ("base", 0.65, 336, "squash")
    assert s.embedding_key == "base|336|squash"


def test_set_saves_and_default_restores():
    assert config.set_value("threshold", "0.7") == 0.7
    assert config.resolve().threshold == 0.7
    assert config.config_path().is_file()
    assert config.set_value("threshold", "default") == 0.65
    assert config.resolve().threshold == 0.65


def test_cli_overrides_beat_saved():
    config.set_value("threshold", "0.7")
    assert config.resolve(threshold=0.8).threshold == 0.8
    assert config.resolve(threshold=None).threshold == 0.7    # option not given


@pytest.mark.parametrize("name, value", [
    ("threshold", "0"), ("threshold", "1.5"), ("threshold", "abc"),
    ("image_size", "300"), ("image_size", "7"), ("batch_size", "0"),
    ("model", "huge"), ("resize_mode", "stretch"), ("device", "tpu"),
    ("nonsense", "1"),
])
def test_invalid_values_rejected(name, value):
    with pytest.raises(config.SettingsError):
        config.set_value(name, value)


def test_extensions_normalised():
    assert config.set_value("extensions", "JPG, .png,heic,.jpg") == (".jpg", ".png", ".heic")


def test_bad_config_file_is_ignored(capsys):
    config.config_path().parent.mkdir(parents=True)
    config.config_path().write_text('{"threshold": 5, "model": "small"}', encoding="utf-8")
    s = config.resolve()
    assert s.threshold == 0.65 and s.model == "small"
    assert "ignoring 'threshold'" in capsys.readouterr().err
