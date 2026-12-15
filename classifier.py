import csv
import hashlib
import os
import re
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parent
TRAIN = Path(os.getenv("TRAIN_FILE", ROOT / "data/train.tsv"))
DEPARTMENTS = {
    "payments": "Платежи",
    "delivery": "Логистика",
    "product_quality": "Контроль качества",
    "tech_support": "Техподдержка",
    "other": "Общая поддержка",
}
CATEGORIES = {
    "payments": "Оплата и возврат средств",
    "delivery": "Доставка",
    "product_quality": "Качество товара",
    "tech_support": "Техническая проблема",
    "other": "Прочее",
}
PRIORITIES = {
    "low": "Низкий",
    "standard": "Стандартный",
    "high": "Высокий",
    "critical": "Критический",
}
RISK = re.compile(
    r"массов\w* (?:сбой|отказ|списан)|(?:для|у) всех (?:пользовател|клиент)|"
    r"ни од(?:ин|ному|ного) (?:из )?(?:покупател|клиент|пользовател)\w* .{0,50}?не (?:смог|мож|уда|получ)|"
    r"никто не может|все (?:платежи|клиенты)|сайт (?:упал|полностью недоступен)|"
    r"утечк\w* (?:персональных )?данных|взлом|чужие (?:данные|заказы)|"
    r"(?:данные|адреса|телефоны|заказы) других (?:людей|пользовател|покупател|клиент)|"
    r"чуж(?:ая|ие) (?:персональн|адрес|карт|информац)|в открытом доступе|"
    r"несанкционирован|без моего согласия|угроз\w* жизни|пострадавш|загорел|взорвал",
    re.IGNORECASE,
)


def read_rows(path):
    with path.open(encoding="utf-8-sig") as source:
        return list(csv.DictReader(source, delimiter="\t"))


def line(row):
    return (
        " ".join((row.get("subject", ""), row["text"]))
        .lower()
        .replace("ё", "е")
        .strip()
    )


class Classifier:
    def __init__(self, path=TRAIN):
        self.threshold = float(os.getenv("CONFIDENCE_THRESHOLD", "0.7"))
        if not 0 <= self.threshold <= 1:
            raise ValueError("Порог должен быть от 0 до 1")
        self.version = "tfidf-2-" + hashlib.sha256(path.read_bytes()).hexdigest()[:10]
        self.models = {}
        rows = read_rows(path)
        texts = [line(r) for r in rows]
        for key, labels in (("department", DEPARTMENTS), ("priority", PRIORITIES)):
            y = [r[key] for r in rows]
            if set(y) != set(labels) or not all(texts):
                raise ValueError(f"Проверьте тексты и классы {key}")
            model = make_pipeline(
                TfidfVectorizer(
                    analyzer="char_wb", ngram_range=(3, 5), sublinear_tf=True
                ),
                LogisticRegression(C=25, class_weight="balanced", max_iter=500),
            )
            with threadpool_limits(limits=1):
                self.models[key] = model.fit(texts, y)

    def predict(self, row):
        text = line(row)
        result = {
            "model_version": self.version,
            "rules_version": 3,
            "threshold": self.threshold,
        }
        for key, model in self.models.items():
            scores = model.predict_proba([text])[0]
            result["predicted_" + key] = str(model.classes_[scores.argmax()])
            result["confidence_" + key] = round(float(scores.max()), 4)
        result["predicted_category"] = result["predicted_department"]
        result["needs_review"] = (
            min(result["confidence_department"], result["confidence_priority"])
            < self.threshold
        )
        result["critical_alert"] = result["predicted_priority"] == "critical" or bool(
            RISK.search(text)
        )
        return result
