import re
from bs4 import BeautifulSoup
from underthesea import word_tokenize


def clean_and_segment(text: str) -> str:
    text = BeautifulSoup(text, "html.parser").get_text(" ")
    text = re.sub(r"[`*_#~]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return word_tokenize(text, format="text")
