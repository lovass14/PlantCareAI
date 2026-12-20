async function api(path, method = "GET", data) {
  const photo = data instanceof Blob;
  const response = await fetch("/api/" + path, {
    method,
    cache: "no-store",
    headers: data && !photo ? { "Content-Type": "application/json" } : {},
    body: photo ? data : JSON.stringify(data),
  });
  if (response.status === 204) return;
  if (response.status === 401 && path !== "auth/login") {
    window.dispatchEvent(new Event("session-ended"));
    throw new Error("Сессия завершена. Войдите снова.");
  }
  const result = await response.json();
  if (!response.ok) {
    throw new Error(typeof result.detail === "string" ? result.detail : "Проверьте заполнение полей");
  }
  return result;
}

function displayAnalysis(row, plant, previous) {
  return {
    ...row,
    plantName: plant.name,
    species: plant.species,
    prevImage: previous?.image || row.image,
    condition: (row.demo ? "Демо · " : "") + row.label,
    date: new Date(row.createdAt).toLocaleString("ru-RU"),
    lowConfidence: row.low_confidence,
    zones: [],
  };
}

function displayPlant(plant) {
  return {
    ...plant,
    addedDate: new Date(plant.addedDate + "T12:00:00").toLocaleDateString("ru-RU", {
      day: "numeric", month: "long", year: "numeric",
    }),
    image: plant.image || "/static/plant.svg",
    location: "",
    status: "unknown",
    statusLabel: "Нет анализа",
    confidence: null,
    timeline: plant.waterings.map(event => ({
      id: "water-" + event.day, type: "water", title: "Полив подтверждён",
      date: event.day.split("-").reverse().join("."),
      time: Date.parse(event.day),
      desc: "Следующий полив: " + event.nextDate.split("-").reverse().join("."),
    })),
  };
}
