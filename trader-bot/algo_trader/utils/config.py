"""Configuration settings for the Alpaca trading client."""

# Accounts Configuration
ACCOUNTS_CONFIG_PATH = "accounts.yaml"

# Trading Configuration
CASH_BUFFER = 5.0          # Cash held back from each account's buys, for price moves before fill
MIN_ORDER_AMOUNT = 1.0     # Alpaca's minimum notional order size

# QQQ Split Check Configuration
SPLIT_CHECK_OVERLAP_DAYS = 5      # Stored rows re-fetched from Massive.com to verify history still matches
SPLIT_CHECK_TOLERANCE = 0.02      # Max relative close difference treated as "same price"
SPLIT_MIN_RATIO_CHANGE = 0.15     # A consistent mismatch smaller than this is bad data, not a split

# Retry Configuration
MAX_RETRY_ATTEMPTS = 3
RETRY_DELAY = 2
RETRY_BACKOFF = 2

# CloudWatch Configuration
CLOUDWATCH_LOG_GROUP = "signal-singaravelan"
CLOUDWATCH_REGION = "us-east-1"

# S3 Configuration
S3_BUCKET_NAME = "signal-singaravelan"  # Replace with your S3 bucket name
S3_REGION = "us-east-1"
S3_KEY_PREFIX = "trade-history/"  # Optional prefix for organizing files

# Notification Configuration
# Email settings (using AWS SES)
EMAIL_FROM = ""  # Replace with your verified SES email
EMAIL_TO = ""        # Replace with your email
EMAIL_REGION = "us-east-1"

# Telegram settings
TELEGRAM_CHAT_ID = "-1003650035424"
SECRETS_MANAGER_SECRET_NAME = "SignalSingaravelanSecrets"
SECRETS_MANAGER_REGION = "us-east-1"