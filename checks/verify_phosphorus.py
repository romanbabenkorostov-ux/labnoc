"""Проверка экспорта по адресам пилотной ведомости и рисунку 2.3.10."""
import sys
from pathlib import Path

from labnoc.portable_html import read_package


def verify(path):
    raw = path.read_bytes()
    package = read_package(raw)
    assert [item["sha256"] for item in package["sources"]] == [
        "de781f6f12b2d7f1a846f9c276894b2e7676f82d0a638f1e2cb9818d61dc6600",
        "1d41a9013dba3306d0dddad3d3cde444cafa8df5298f23d3b8fdb11d4e7062f4",
    ]
    expected = [
        ("контроль", ["16,2", "17,1", "16,5"], "16,6"),
        ("0,5% НК@АУ", ["17,5", "16,4", "16,8"], "16,9"),
        ("1% НК@АУ", ["16,3", "17,2", "16,6"], "16,7"),
        ("2 % НК@АУ", ["17,9", "18,8", "18,2"], "18,3"),
    ]
    sections = raw.decode().split("<details")[1:]
    for index, (part, case) in enumerate(zip(sections, expected, strict=True)):
        variant, values, published = case
        part = part.split("</details>")[0]
        assert f"<summary>{variant}</summary>" in part
        for address, number in enumerate(values, 3 + index * 3):
            assert f"Лист1!R{address}</td><td>{number}</td>" in part
        assert f"Рисунок 2.3.10 · точка {index}" in part
        assert f"<strong>{published} мг/кг</strong>" in part
        assert "Вопрос автору" in part and "word/charts/chart14.xml" in part


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
