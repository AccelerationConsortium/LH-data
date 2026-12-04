# Supplementary information for Hamilton

These are supplementary information files for work with a Hamilton liquid handler. They contain the suggestion service used to plan dispense campaigns on that instrument: target volumes, pipette parameters, and the measurements that followed each suggestion.

The main code is DispenseRite:

https://github.com/AccelerationConsortium/dispense-rite

This folder is separate from that repository. It contains the campaign API, suggestion strategies, optimizers, database schema, tests, and the operator UI. Run commands from this directory.

## What you can run

```bash
python -m pip install -r suggestion_v1/requirements.txt
set PYTHONPATH=.
python -m pytest suggestion_v1/tests -q
```

On macOS or Linux, use `export PYTHONPATH=.` instead of `set`.

The end-to-end test talks to a Postgres database and stays skipped unless `RUN_E2E_SUGGESTION_V1=1`.

To start the API against a local database:

```bash
cp suggestion_v1/.env.example suggestion_v1/.env
```

On Windows PowerShell, use `Copy-Item suggestion_v1\.env.example suggestion_v1\.env`.

Edit `.env` and set your own database password, then from `suggestion_v1/`:

```bash
docker compose --profile local-db up --build
```

`seed_demo` inserts a demo device and a water liquid. `examples/campaign_example.json` is a synthetic campaign body for that database. `device_id` and `liquid_id` in the example are not taken from a lab database.

Plate resources need the optional `pylabrobot` package. The suggestion tests do not.

## What was removed

This copy does not include:

- measured campaign exports, plots, or raw result tables
- lab campaign drafts, instrument serials, or hardware nicknames
- database names, passwords, API keys, and service hostnames from the original deployment
- home-directory paths

Connection settings in `.env.example` are placeholders. Replace them before use. The trough layout in `suggestion_v1/trough/protocol.py` uses example liquid ids (`1` water, `2` ethanol, `3` glycerol) and example deck slots. Point those at your own liquids table and deck before running on hardware. The 8-trough plate in `labware_8trough.py` uses placeholder dimensions.

BO-MCP is an optional external optimizer. The Compose file does not attach to any external network and does not set a BO-MCP address.
