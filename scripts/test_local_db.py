import sys
import os
import numpy as np
import logging

# Ensure ml_tools is in path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from ml_tools.database.sqlite_db import LocalSQLiteDatabase

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def test_db():
    db_file = \"test_procurement.db\"
    if os.path.exists(db_file):
        os.remove(db_file)
        
    db = LocalSQLiteDatabase(db_file)
    
    # Mock data
    docs = [
        (\"Laptop for procurement department\", {\"category\": \"hardware\"}),
        (\"Office chairs and desks for the new floor\", {\"category\": \"furniture\"}),
        (\"Software licenses for cloud services\", {\"category\": \"software\"}),
        (\"Cleaning supplies for the warehouse\", {\"category\": \"maintenance\"}),
    ]
    
    logger.info(\"Inserting mock documents...\")
    for content, meta in docs:
        # Create a mock 128-dim vector
        mock_vector = np.random.rand(128).tolist()
        db.save_document(content, meta, mock_vector)
    
    # Perform a search
    query_text = \"software\"
    # Create a query vector similar to a hypothetical document
    query_vector = np.random.rand(128).tolist()
    
    logger.info(f\"Performing hybrid search for: '{query_text}'\")
    results = db.hybrid_search(query_text, query_vector, top_k=3)
    
    print(\"\\n--- Search Results ---\")
    for i, res in enumerate(results):
        print(f\"{i+1}. [Score: {res['combined_score']:.4f}] {res['content']}\")
        print(f\"   Metadata: {res['metadata']}\\n\")
    
    db.close()
    if os.path.exists(db_file):
        os.remove(db_file)

if __name__ == \"__main__\":
    test_db()
