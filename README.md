# Picnic Bring Sync

[![CI](https://github.com/LucasRll/ha-picnic-bring-sync/actions/workflows/ci.yaml/badge.svg)](https://github.com/LucasRll/ha-picnic-bring-sync/actions/workflows/ci.yaml)

A Home Assistant app that moves your **Bring!** shopping list into your **Picnic** shopping cart with one click.

> [!NOTE]
> **This app is 100% AI-generated.** All code, documentation and assets were written by an AI assistant (Claude by Anthropic). Review the code before you use it and use it at your own risk.

> [!IMPORTANT]
> The app's user interface and in-app documentation are in **German**.

## Features

- Lists all open items of your Bring! list, each with a checkbox (all selected by default)
- Reads quantities from the Bring! item description (`2x`, `3 Stück`, `2 Dosen`, …); you can change them before syncing
- **Search term mappings**: a custom Picnic search term per Bring! item (e.g. `Aufschnitt` → `veganer Aufschnitt`), stored permanently
- Items added to Picnic are **checked off** in Bring!; items Picnic can't find stay on the list
- Progress view with loading animation, a result dialog and a Home Assistant notification (optionally also to a `notify.*` service)
- History of the last 30 syncs
- Works on desktop and mobile, light and dark mode
- Security rating 8/8: Ingress only (no exposed ports), custom AppArmor profile, no extra privileges

## How it works

The app only talks to Home Assistant, not to Bring! or Picnic directly. It uses the to-do entities created by the official **Bring!** and **Picnic** integrations:

1. `todo.get_items` reads the open items of the Bring! list.
2. For each selected item, `todo.add_item` is called on the Picnic cart entity, once per unit of the quantity. The Picnic integration searches for the term and adds the **first search result** to the cart.
3. If that worked, `todo.update_item` marks the Bring! item as completed.

Because Picnic always picks the first search result, generic names such as "Getränke" or "Kräuter" often give random products. Use mappings for those.

## Requirements

- Home Assistant OS or Supervised (apps are required)
- The [Bring!](https://www.home-assistant.io/integrations/bring/) integration
- The [Picnic](https://www.home-assistant.io/integrations/picnic/) integration

## Installation

[![Add repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FLucasRll%2Fha-picnic-bring-sync)

1. Go to **Settings → Apps → App store → ⋮ → Repositories** and add `https://github.com/LucasRll/ha-picnic-bring-sync`.
2. Install **Picnic Bring Sync**.
3. In the **Configuration** tab, set both to-do entities and start the app.
4. Open **Picnic Sync** from the sidebar.

## Configuration

| Option | Description | Default |
|---|---|---|
| `bring_entity` | To-do entity of your Bring! list | `todo.bring` |
| `picnic_entity` | To-do entity of your Picnic cart | `todo.picnic_warenkorb` |
| `max_quantity` | Maximum quantity per item (guards against typos) | `10` |
| `notification` | Create a Home Assistant notification after each sync | `true` |
| `notify_service` | Optional additional notify service, e.g. `notify.mobile_app_my_phone` | – |

If an entity doesn't exist, the app shows all available to-do lists so you can pick the right one.

## Data

Mappings and history are stored in the app's `/data` folder and are included in Home Assistant backups.

## Development

No external dependencies, only the Python standard library.

```bash
# Start a fake Home Assistant API
python tests/mock_ha.py 8123

# Run the app locally
cd picnic_bring_sync/app
HA_URL=http://127.0.0.1:8123/api DATA_DIR=/tmp/pbs PORT=8099 python main.py
# open http://localhost:8099

# Install the dev tools and run the tests and linters
pip install -r requirements-dev.txt
python -m pytest
ruff check . && ruff format --check .
mypy picnic_bring_sync/app
```

Lint and type-check settings live in `pyproject.toml`. The GitHub Actions workflow in `.github/workflows/ci.yaml` runs the app linter, Ruff, mypy, pytest, ESLint and a Docker build on every push and pull request.

## License

[MIT](LICENSE)
