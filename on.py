import matplotlib.pyplot as plt
import numpy as np

# Вихідні дані вимірювань КІВС (г/м²) та еталонні значення
samples = [
    {
        "title": "Покази КІВС у часі — Зразок 1 (еталон 47,0 г/м²)",
        "filename": "grafik_1.png",
        "ref": 47.0,
        "y_lim": (40, 55),
        "x_step": 1,
        "data": [
            50, 47, 47, 47, 47, 43, 43, 43, 43, 43,
            50, 47, 47, 47, 50, 50, 50, 47, 47, 47,
            47, 47, 47, 47, 50, 47,
        ],
    },
    {
        "title": "Покази КІВС у часі — Зразок 2 (еталон 59,5 г/м²)",
        "filename": "grafik_2.png",
        "ref": 59.5,
        "y_lim": (55, 66),
        "x_step": 2,
        "data": [
            57, 63, 63, 60, 60, 57, 57, 57, 63, 63,
            60, 60, 57, 57, 57, 60, 60, 63, 63, 60,
            63, 57, 57, 63, 60, 60, 60, 57, 57, 57,
            57, 57, 60, 60, 60, 60, 60, 60, 60,
        ],
    },
    {
        "title": "Покази КІВС у часі — Зразок 3 (еталон 77,1 г/м²)",
        "filename": "grafik_3.png",
        "ref": 77.1,
        "y_lim": (70, 86),
        "x_step": 2,
        "data": [
            73, 73, 80, 80, 83, 73, 73, 73, 73, 73,
            83, 80, 77, 77, 73, 73, 73, 80, 80, 77,
            77, 77, 77, 77, 77, 77, 77, 80, 73, 73,
            80, 80, 80, 80, 73, 73, 73, 73, 73, 83,
            73, 73, 77, 77, 73, 73, 80, 80, 80,
        ],
    },
]

for s in samples:
    y = np.array(s["data"], dtype=float)
    x = np.arange(1, len(y) + 1)
    ref = s["ref"]
    mean_val = y.mean()
    low_5 = ref * 0.95
    high_5 = ref * 1.05

    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=200)

    ax.plot(x, y, marker="o", markersize=4, linewidth=2, color="#1f5aa6", label="mₛ КІВС, г/м²")
    ax.hlines(ref, 1, len(y), colors="#111111", linestyles="--", linewidth=2, label="Еталон, г/м²")
    ax.hlines(mean_val, 1, len(y), colors="#c0392b", linestyles="--", linewidth=2, label="Середнє, г/м²")
    ax.hlines(low_5, 1, len(y), colors="#1e8449", linestyles="--", linewidth=2, label="Нижня межа −5 %")
    ax.hlines(high_5, 1, len(y), colors="#27ae60", linestyles="--", linewidth=2, label="Верхня межа +5 %")

    ax.set_title(s["title"], fontsize=11, fontweight="bold", pad=10)
    ax.set_xlabel("№ виміру", fontsize=10, fontweight="bold")
    ax.set_ylabel("mₛ, г/м²", fontsize=10, fontweight="bold")
    ax.set_xlim(0.5, len(y) + 0.5)
    ax.set_ylim(*s["y_lim"])
    ax.set_xticks(np.arange(1, len(y) + 1, s["x_step"]))

    ax.grid(axis="y", linestyle="-", alpha=0.5)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax.legend(loc="center left", bbox_to_anchor=(1.02, 0.5), frameon=False, fontsize=9)
    plt.tight_layout()
    plt.savefig(s["filename"], dpi=200, bbox_inches="tight")
    plt.close()
    print(f"Збережено {s['filename']} (середнє = {mean_val:.2f}, СКВ = {y.std(ddof=1):.2f})")