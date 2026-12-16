"""Synthetic inputs for the real-weights checks (no student data)."""

PYTHON_SHORT = """def fizzbuzz(n):
    out = []
    for i in range(1, n + 1):
        if i % 15 == 0:
            out.append("FizzBuzz")
        elif i % 3 == 0:
            out.append("Fizz")
        elif i % 5 == 0:
            out.append("Buzz")
        else:
            out.append(str(i))
    return out
"""

JAVA_MEDIUM = """import java.util.HashMap;
import java.util.Map;

/**
 * Simple in-memory key-value store with a hit counter.
 */
public class Store {
    private final Map<String, String> data = new HashMap<>();
    private int hits = 0;

    public void put(String key, String value) {
        if (key == null) {
            throw new IllegalArgumentException("key must not be null");
        }
        data.put(key, value);
    }

    public String get(String key) {
        String value = data.get(key);
        if (value != null) {
            hits++;
        }
        return value;
    }

    public int getHits() {
        return hits;
    }

    public static void main(String[] args) {
        Store s = new Store();
        s.put("a", "1");
        System.out.println(s.get("a") + " " + s.getHits());
    }
}
"""


def cpp_long() -> str:
    """A C++ file well over one 510-token window (about 2.5k tokens), so the last window is partial."""
    parts = ["#include <iostream>\n#include <vector>\n#include <string>\n\nnamespace geo {\n"]
    for i in range(24):
        parts.append(
            f"""
// Computes the area of shape number {i}.
double area_{i}(const std::vector<double>& sides) {{
    double total = 0.0;
    for (size_t k = 0; k < sides.size(); ++k) {{
        total += sides[k] * {i + 1}.5;
    }}
    return total / {i + 2}.0;
}}
"""
        )
    parts.append(
        "\n}  // namespace geo\n\nint main() {\n    std::vector<double> v{1.0, 2.0, 3.0};\n"
        "    std::cout << geo::area_3(v) << std::endl;\n    return 0;\n}\n"
    )
    return "".join(parts)


CODE_FILES = [
    {"path": "app/fizzbuzz.py", "language": "python", "content": PYTHON_SHORT},
    {"path": "src/Store.java", "language": "java", "content": JAVA_MEDIUM},
    {"path": "src/geo.cpp", "language": "cpp", "content": cpp_long()},
]

TEXT_MARKDOWN = """# Отчёт по лабораторной работе №3

## Цель работы

Изучить **алгоритмы сортировки** и сравнить их «на практике» — по времени работы и числу сравнений…

- Сортировка пузырьком;
- Быстрая сортировка;
- Сортировка слиянием.

> Примечание: все измерения проводились на одном и том же ноутбуке.

| Алгоритм | Время, мс |
|---|---:|
| Пузырьком | 120 |
| Быстрая | 4 |

Подробности см. в [репозитории](https://example.com/repo). Ёмкость памяти не учитывалась.

```python
print("код в отчёте")
```

В ходе работы я выяснил, что быстрая сортировка на случайных данных работает заметно быстрее,
а сортировка слиянием даёт стабильный результат и предсказуемое время.
"""


def text_long() -> str:
    """Russian text that tokenizes to more than read_length (8192) tokens: only the head window is used."""
    paragraph = (
        "Лабораторная работа номер {n} была посвящена изучению структур данных. Сначала я реализовал стек "
        "и очередь на основе массива, затем сравнил их с вариантами на связном списке. Для каждой структуры "
        "я измерил время вставки и удаления элементов при разном объёме данных и записал результаты в таблицу. "
        "Оказалось, что массив выигрывает на небольших объёмах, а связный список удобнее при частых вставках. "
    )
    return "\n\n".join(paragraph.format(n=n) for n in range(1, 160))
