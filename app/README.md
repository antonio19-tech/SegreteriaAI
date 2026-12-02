# AgenteAI: server and client

```
app/
  server/            data and logic
    customer/          customer agent: chat, confirmations, WhatsApp
      agent.py, conversations.py, whatsapp.py
    owner/             owner agent (terminal) and the API used by the client
      agent.py, api.py
    reservations.py, management.py, room.py, auth.py, settings.py, restore.py, evaluation.py
    run_api.py, run_whatsapp.py, main.py, config.json
  client/            phone app: HTML/JS pages + small server that serves them
    index.html, app.js, style.css, manifest.json, serve.py
```

## Start (three terminals, each in its own folder)

| What | Folder | Command |
|---|---|---|
| Owner API | `server` | `python run_api.py` |
| Owner app | `client` | `python serve.py` or `python serve.py rete` |
| Customer server (WhatsApp) | `server` | `python run_whatsapp.py` |

The app opens at `http://127.0.0.1:8080`. With `rete` it also opens from the phone on the same Wi-Fi.
First time, create the owner password with `python auth.py` (folder `server`).

Tests without WhatsApp: `python main.py` (customer/owner menu) or `python run_whatsapp.py simula`.

## How they talk

The client talks only to its own small server (port 8080), which forwards `/api/...` to the owner API
(port 8081, reachable only from this PC). The customer server uses port 8000.
WhatsApp keys live in `server/whatsapp.json`.

## Tests

In `server`: `python -m pytest test`. In `client`: `python -m pytest test`.
