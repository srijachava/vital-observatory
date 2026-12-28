"""Loopback-only onboarding. Secrets never enter logs or API responses."""
import json
import os
from pathlib import Path
import secrets
import httpx
from pydantic import BaseModel, SecretStr

PROJECT_URL = 'https://kwygxbetiwvbhmdkfsqw.supabase.co'
PRIVATE_CONFIG = Path('outputs/supabase-config.json')
SETUP_TOKEN = secrets.token_urlsafe(32)
SETTING_NAMES = ('SUPABASE_URL','SUPABASE_SECRET_KEY','SUPABASE_OWNER_ID','SUPABASE_PUBLISHABLE_KEY')


def load_settings() -> None:
    if PRIVATE_CONFIG.exists():
        values = json.loads(PRIVATE_CONFIG.read_text())
        for name in SETTING_NAMES:
            if values.get(name):
                os.environ.setdefault(name,values[name])


def public_key() -> str:
    path=Path('.env.supabase.example')
    if path.exists():
        for line in path.read_text().splitlines():
            if line.startswith('SUPABASE_PUBLISHABLE_KEY='):
                return line.partition('=')[2].strip()
    return os.getenv('SUPABASE_PUBLISHABLE_KEY','')


class SetupRequest(BaseModel):
    setup_token: str
    secret_key: SecretStr
    email: str
    password: SecretStr


class SetupFailure(Exception):
    pass


def provision(body: SetupRequest, client: httpx.Client | None = None) -> dict:
    """Validate the key and sign-in, creating the first reviewer if necessary."""
    secret=body.secret_key.get_secret_value().strip()
    password=body.password.get_secret_value()
    email=body.email.strip()
    if not secret.startswith('sb_secret_'):
        raise SetupFailure('Use the server secret key beginning sb_secret_ from this project’s API Keys page.')
    if len(password)<12 or '@' not in email or len(email)>320:
        raise SetupFailure('Enter a valid reviewer email and a password of at least 12 characters.')
    if not public_key():
        raise SetupFailure('Project publishable key is missing. Restore the project connection template.')
    own=client is None
    client=client or httpx.Client(timeout=20)
    try:
        admin={'apikey':secret}
        # Validate both privileged access and the previously applied schema before any user creation.
        check=client.get(PROJECT_URL+'/rest/v1/monitoring_replays',
                         headers=admin,params={'select':'id','limit':1})
        if check.status_code!=200:
            raise SetupFailure('The server key could not access the project tables. Check the key and project.')
        # Try existing credentials first, allowing setup to recover after a partially completed attempt.
        login=client.post(PROJECT_URL+'/auth/v1/token',params={'grant_type':'password'},
                          headers={'apikey':public_key()},json={'email':email,'password':password})
        if login.status_code!=200:
            created=client.post(PROJECT_URL+'/auth/v1/admin/users',headers=admin,
                        json={'email':email,'password':password,'email_confirm':True})
            if created.status_code not in (200,201):
                raise SetupFailure('Could not create the reviewer. If this email already exists, enter its current password.')
            login=client.post(PROJECT_URL+'/auth/v1/token',params={'grant_type':'password'},
                              headers={'apikey':public_key()},json={'email':email,'password':password})
            if login.status_code!=200:
                raise SetupFailure('Reviewer was created but sign-in failed. Check Supabase email/password sign-in settings and retry.')
        reviewer=login.json()['user']['id']
        return {'SUPABASE_URL':PROJECT_URL,'SUPABASE_SECRET_KEY':secret,
                'SUPABASE_OWNER_ID':reviewer,'SUPABASE_PUBLISHABLE_KEY':public_key()}
    except httpx.HTTPError:
        raise SetupFailure('Could not reach Supabase. Check your connection and try again.') from None
    finally:
        if own:
            client.close()


def save_settings(values: dict) -> None:
    PRIVATE_CONFIG.parent.mkdir(parents=True,exist_ok=True)
    temp=PRIVATE_CONFIG.with_suffix('.tmp')
    fd=os.open(temp,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    try:
        with os.fdopen(fd,'w') as file:
            json.dump(values,file)
        os.chmod(temp,0o600)
        temp.replace(PRIVATE_CONFIG)
    finally:
        if temp.exists():
            temp.unlink()


def setup_html() -> str:
    page=Path('web/setup.html').read_text()
    return page.replace('__SETUP_TOKEN__',SETUP_TOKEN)
