from app import config


def test_local_defaults():
    assert config.SESSION_COOKIE == 'vault_session'
    assert config.SESSION_MAX_AGE == 604800
    assert config.SESSION_DOWNLOAD_LIMIT == 20
    assert config.IP_DOWNLOAD_LIMIT == 40
    assert config.FILE_TTL_DAYS == 7
    assert config.STORAGE_QUOTA_BYTES == 53687091200
    assert config.MIN_FREE_BYTES == 1073741824
    assert config.DEFAULT_RESERVE_BYTES == 1073741824
    assert config.COOKIE_SECURE is False
    assert config.TRUST_PROXY is False
    assert config.SENDFILE is False
