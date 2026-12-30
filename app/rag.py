from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_core.vectorstores import InMemoryVectorStore
from sklearn.feature_extraction.text import TfidfVectorizer

from app.config import ROOT
from app.schemas import FaqAnswer


class TfidfEmbeddings(Embeddings):
    # enough for a 10 entry FAQ, swap for a real embedding model if it grows

    def __init__(self, corpus: list[str]):
        self.vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True).fit(corpus)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.vectorizer.transform(texts).toarray().tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def load_faq() -> list[Document]:
    sections = (ROOT / "data/faq.md").read_text(encoding="utf-8").split("\n## ")[1:]
    return [Document(page_content=s.strip(), metadata={"title": s.split("\n")[0].strip()}) for s in sections]


class FaqAgent:
    MIN_SCORE = 0.1  # below this the entry shares almost no words with the question

    def __init__(self, faq_chain):
        docs = load_faq()
        self.chain = faq_chain
        self.store = InMemoryVectorStore(TfidfEmbeddings([d.page_content for d in docs]))
        self.store.add_documents(docs)

    def retrieve(self, question: str, k: int = 3) -> list[Document]:
        if not any(self.store.embedding.embed_query(question)):
            return []
        return [d for d, score in self.store.similarity_search_with_score(question, k=k) if score >= self.MIN_SCORE]

    def answer(self, question: str, language: str = "en") -> FaqAnswer:
        docs = self.retrieve(question)
        if not docs:
            return FaqAnswer(found=False)
        return self.chain.invoke({"question": question, "language": "Hindi" if language == "hi" else "English",
                                  "context": "\n\n".join(d.page_content for d in docs)})
