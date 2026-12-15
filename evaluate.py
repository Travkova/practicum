"""Оценка на отдельном TSV. В отчёт попадают номера строк, без текстов клиентов."""

import sys
from collections import Counter
from pathlib import Path

from sklearn.metrics import classification_report, confusion_matrix

from classifier import DEPARTMENTS, PRIORITIES, ROOT, TRAIN, Classifier, line, read_rows


def evaluate(path):
    train, test = read_rows(TRAIN), read_rows(path)
    if set(map(line, train)).intersection(map(line, test)):
        raise ValueError("Найдены совпадения train и test")
    model = Classifier()
    predictions = [model.predict(r) for r in test]
    print("# Проверка классификаторов\n")
    print(
        f"Версия `{model.version}`. Обучение — {len(train)}, проверка — {len(test)} ({path.name})."
    )
    print("Демонстрационные результаты не подтверждают KPI на архиве магазина.\n")
    for key, labels in (
        ("department", list(DEPARTMENTS)),
        ("priority", list(PRIORITIES)),
    ):
        truth = [r[key] for r in test]
        if set(truth) != set(labels):
            raise ValueError("Нужны все классы из справочника")
        guesses = [p["predicted_" + key] for p in predictions]
        baseline = Counter(r[key] for r in train).most_common(1)[0][0]
        print(f"## {key}\n")
        print("| Модель | Macro F1 | Weighted F1 | Micro F1 |\n|---|---|---|---|")
        for name, y in [
            (f"Частый класс {baseline}", [baseline] * len(test)),
            ("TF-IDF + LR", guesses),
        ]:
            report = classification_report(
                truth, y, labels=labels, output_dict=True, zero_division=0
            )
            print(
                f"| {name} | {report['macro avg']['f1-score']:.3f} | {report['weighted avg']['f1-score']:.3f} | {report['accuracy']:.3f} |"
            )
        print("\nСтроки соответствуют истинным классам, столбцы — прогнозам.\n")
        print("| Класс | " + " | ".join(labels) + " |\n|" + "---|" * (len(labels) + 1))
        for label, counts in zip(
            labels, confusion_matrix(truth, guesses, labels=labels)
        ):
            print(f"| {label} | " + " | ".join(map(str, counts)) + " |")
        print()
    for name, flags in [
        ("Модель", [g == "critical" for g in guesses]),
        ("Модель и предупреждения", [p["critical_alert"] for p in predictions]),
    ]:
        fn = [
            i
            for i, (t, f) in enumerate(zip(truth, flags), 2)
            if t == "critical" and not f
        ]
        fp = [
            i for i, (t, f) in enumerate(zip(truth, flags), 2) if t != "critical" and f
        ]
        tp = sum(flags) - len(fp)
        print(
            f"**{name}** — recall critical {tp / truth.count('critical'):.3f}, precision {tp / max(sum(flags), 1):.3f}.\n"
        )
        print(
            f"Пропуски — {len(fn)} (строки {fn}). Ложные тревоги — {len(fp)} (строки {fp}).\n"
        )


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "data/check.tsv")
