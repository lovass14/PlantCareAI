from pathlib import Path
from math import floor

import cv2
import numpy as np
import torch
from torchvision import transforms
from torchvision.models import mobilenet_v3_small

from app.schemas import AnalysisResult


THRESHOLD = 0.70
CARE = {
    "healthy": (
        "Здоровый вид", "Явных признаков пятен или подсыхания на снимке не видно.",
        ["Сохраняйте подходящее для вида освещение.", "Регулярно осматривайте молодые листья."],
    ),
    "spots": (
        "Пятна", "На листьях возможны пятна. По снимку нельзя установить их причину.",
        ["Осмотрите обе стороны листьев.", "Сравните размер пятен на повторном снимке через несколько дней."],
    ),
    "dry": (
        "Сухие листья", "На фото возможны подсохшие участки листьев.",
        ["Проверьте грунт перед поливом.", "Убедитесь, что рядом нет источника горячего воздуха."],
    ),
}


class ImageAnalyzer:
    def __init__(self, path: Path):
        state = torch.load(path, map_location="cpu", weights_only=True)
        self.labels = tuple(state["labels"])
        if (state["architecture"] != "mobilenet_v3_small" or len(self.labels) != 3
                or set(self.labels) != set(CARE) or state["size"] != 224):
            raise ValueError("Несовместимые веса PlantCare AI")
        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.model = mobilenet_v3_small(weights=None, num_classes=len(self.labels))
        self.model.load_state_dict(state["model"])
        self.model.eval()
        # Порядок RGB и масштабирование должны совпадать с обучением.
        self.transform = transforms.Compose([
            transforms.ToPILImage(), transforms.Resize((state["size"], state["size"])),
            transforms.ToTensor(), transforms.Normalize(state["mean"], state["std"]),
        ])

    @torch.inference_mode()
    def analyze(self, photo: Path) -> AnalysisResult:
        bgr = cv2.imdecode(np.frombuffer(photo.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError("Не удалось прочитать изображение")
        image = self.transform(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        scores = self.model(image.unsqueeze(0))[0].softmax(dim=0)
        score, index = scores.max(dim=0)
        return describe(self.labels[index.item()], score.item())


def describe(class_id: str, score: float) -> AnalysisResult:
    label, summary, recommendations = CARE[class_id]
    low = score < THRESHOLD
    if low:
        summary = "Надёжно определить состояние не удалось. Наиболее близкий класс — «" + label + "»."
        label = "Состояние не определено"
        recommendations = ["Снимите один лист крупным планом при рассеянном дневном свете.",
                           "Повторите анализ, убедившись, что лист в фокусе."]
    return AnalysisResult(
        class_id=class_id, label=label, confidence=floor(score * 100), demo=False,
        low_confidence=low, summary=summary, recommendations=recommendations,
    )
