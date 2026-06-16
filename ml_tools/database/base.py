from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional

class BaseDatabase(ABC):
    \"\"\"
    Abstract base class for procurement-ai database implementations.
    \"\"\"

    @abstractmethod
    def connect(self) -> None:
        \"\"\"Establish connection to the database.\"\"\"
        pass

    @abstractmethod
    def save_document(self, content: str, metadata: Dict[str, Any], vector: List[float]) -> str:
        \"\"\"
        Save a document with its metadata and vector embedding.
        Returns the document ID.
        \"\"\"
        pass

    @abstractmethod
    def hybrid_search(self, query_text: str, query_vector: List[float], top_k: int = 5) -> List[Dict[str, Any]]:
        \"\"\"
        Perform a hybrid search combining keyword and vector similarity.
        \"\"\"
        pass
