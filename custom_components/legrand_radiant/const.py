"""Constants for the Legrand Radiant integration."""

from __future__ import annotations

DOMAIN = "legrand_radiant"

# Config entry keys
CONF_EMAIL = "email"
CONF_PASSWORD = "password"
CONF_REFRESH_TOKEN = "refresh_token"

# Options keys
CONF_SCAN_INTERVAL = "scan_interval"

# Polling
DEFAULT_SCAN_INTERVAL = 30  # seconds
MIN_SCAN_INTERVAL = 10  # seconds

PLATFORMS = ["switch"]

# --- Azure AD B2C OAuth configuration (reverse-engineered from the iOS app) ---
# Ported verbatim from homebridge-legrand-radiant (src/legrandAuth.ts).
AUTH_BASE_URL = "https://login.eliotbylegrand.com"
AUTH_TENANT = "eliotclouduamprd.onmicrosoft.com"
AUTH_POLICY = "B2C_1_ambientwifi_SignUpOrSignIn"

AUTHORIZE_URL = (
    f"{AUTH_BASE_URL}/{AUTH_TENANT}/b2c_1_ambientwifi_signuporsignin"
    "/oauth2/v2.0/authorize"
)
TOKEN_URL = (
    f"{AUTH_BASE_URL}/{AUTH_TENANT}/b2c_1_ambientwifi_signuporsignin"
    "/oauth2/v2.0/token"
)
SELF_ASSERTED_URL = (
    f"{AUTH_BASE_URL}/{AUTH_TENANT}/B2C_1_ambientwifi_SignUpOrSignIn/SelfAsserted"
)
CONFIRMED_URL = (
    f"{AUTH_BASE_URL}/{AUTH_TENANT}"
    "/B2C_1_ambientwifi_SignUpOrSignIn/api/CombinedSigninAndSignup/confirmed"
)

CLIENT_ID = "d6f3606b-c2fe-4376-a6dd-dd929cbde18d"
REDIRECT_URI = "msald6f3606b-c2fe-4376-a6dd-dd929cbde18d://auth"
SCOPES = (
    "https://eliotclouduamprd.onmicrosoft.com/security/access.full "
    "openid profile offline_access"
)

# --- Cloud API configuration (reverse-engineered from app traffic) ---
# Ported verbatim from homebridge-legrand-radiant (src/legrandCloudApi.ts).
API_BASE_URL = "https://api.developer.legrand.com"
SUBSCRIPTION_KEY = "934c78d6eeb34879a9b66681f30b14fe"

# User-Agent strings impersonating the iOS app.
AUTH_USER_AGENT = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X)"
API_USER_AGENT = (
    "Ambient/3.0.2 (us.legrand.wiambientlighting; build:1; iOS 26.2.0) "
    "Alamofire/4.7.3"
)

# Device types reported by the API
DEVICE_TYPE_SWITCH = "wifiSwitch"
