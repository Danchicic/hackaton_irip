"""Guards the tokenizers API the text algorithm depends on (``tokenizers`` 1.x removed ``Tokenizer.encode``)."""

from tokenizers import Tokenizer, models, pre_tokenizers


def test_tokenizers_encode_api_available():
    assert callable(getattr(Tokenizer, "encode", None)), "tokenizers.Tokenizer.encode is missing: pin tokenizers<1"
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0, "привет": 1, "мир": 2}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.Whitespace()
    tokenizer.no_truncation()
    tokenizer.no_padding()
    assert tokenizer.encode("привет мир тест", add_special_tokens=False).ids == [1, 2, 0]
