# Local SQLite & Vector Database

This module provides a lightweight, local-first database solution for the SCG Procurement AI system, utilizing SQLite for metadata storage and NumPy for vector similarity search.

## Features
- **Local SQLite Storage**: Stores document text and metadata.
- **Vector Search**: Uses NumPy to calculate cosine similarity in-memory.
- **Hybrid Search**: Combines SQL keyword matching with vector similarity.
- **Robustness**: Includes logging, typing, and clean OOP design.

## Prerequisites
Ensure you have the following installed:
- Python 3.8+
- NumPy

## Installation
Install dependencies via pip:
```bash
pip install numpy
```

## Running the Test Script
To verify the local database implementation, run the provided test script:

```bash
python scripts/test_local_db.py
```

This script will:
1. Initialize a temporary SQLite database.
2. Insert mock documents with random 128-dimensional vectors.
3. Execute a hybrid search query.
4. Display the results and clean up.

## File Structure
- `ml_tools/database/base.py`: Abstract base class definition.
- `ml_tools/database/sqlite_db.py`: SQLite and NumPy implementation.
- `scripts/test_local_db.py`: CLI test utility.
