#!/bin/bash
# Seed database with test data

cd "$(dirname "$0")/.."

# Load environment variables from .env
if [ -f .env ]; then
  export $(grep -v '^#' .env | xargs)
fi

# Run seed script
npx ts-node scripts/seed-db.ts

echo "Seed completed!"