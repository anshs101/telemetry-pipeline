#!/bin/bash
# Registers the schema and table config with Pinot's Controller.
#
# Pinot's Controller exposes a REST API for cluster admin tasks like this --
# there's no config file it reads on startup for this; you POST it in.
#
# Usage: ./scripts/init_pinot.sh

set -e

CONTROLLER_URL="http://localhost:9000"

echo "Registering schema..."
curl -s -X POST -H "Content-Type: application/json" \
  -d @pinot/schema.json \
  "$CONTROLLER_URL/schemas"
echo ""

echo "Registering table..."
curl -s -X POST -H "Content-Type: application/json" \
  -d @pinot/table-config.json \
  "$CONTROLLER_URL/tables"
echo ""

echo "Done. Check http://localhost:9000 to confirm the table shows up."
