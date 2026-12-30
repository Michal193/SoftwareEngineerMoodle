"""Provider double for the offline login benchmark. It issues synthetic tokens only."""
import os
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

app = FastAPI()


@app.get('/health')
def health():
    return {'status': 'ok'}


@app.post('/auth/v1/token')
async def token(request: Request):
    body = await request.json()
    account = re.fullmatch(r'load-([1-9][0-9]{0,3})@example\.invalid', body.get('email', ''))
    if not account or body.get('password') != os.environ['LOGIN_LOAD_PASSWORD']:
        return JSONResponse({'error_code': 'invalid_credentials'}, status_code=400)
    number = int(account[1])
    return {
        'access_token': 'synthetic-load-token',
        'token_type': 'bearer',
        'expires_in': 3600,
        'user': {'id': f'10000000-0000-4000-8000-{number:012x}'},
    }
