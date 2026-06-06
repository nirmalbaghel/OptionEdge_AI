# OptionEdge_AI v11.28.18 - Telegram SSL Certificate Reliability Fix

## Fix
- Added certifi-backed SSL context for Telegram Bot API HTTPS calls.
- Applied the same SSL handling to normal Telegram alerts, trade confirmation polling/posting, and trade preview image upload.
- Added config flags: `ssl_verify`, `use_certifi`, and `ca_bundle_path`.
- Kept SSL verification enabled by default. No unsafe certificate bypass is used in production defaults.

## Config
```yaml
telegram:
  ssl_verify: true
  use_certifi: true
  ca_bundle_path: ""

notifications:
  telegram:
    ssl_verify: true
    use_certifi: true
    ca_bundle_path: ""
```

## Validation
- Python compile check passed.
- Telegram SSL helper tests passed.
