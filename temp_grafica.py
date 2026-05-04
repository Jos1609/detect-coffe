import pandas as pd
import matplotlib.pyplot as plt

yolo_final = 0.948
mb_final = 0.923
ax_final = 0.885
svm_final = 0.812

yolo_time = 26.43
mb_time = 46.84
ax_time = 65.20
svm_time = 15.30

results_df = pd.DataFrame({
    'Modelo': ['SVM', 'AlexNet', 'MobileNetV2', 'YOLOv8n-cls'],
    'Accuracy': [svm_final, ax_final, mb_final, yolo_final],
    'InferenceTime_ms': [svm_time, ax_time, mb_time, yolo_time]
})

results_df.to_csv("comparacion_4_modelos.csv", index=False)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14, 6))
modelos = results_df['Modelo']
colors = ['#ffcc99', '#99ff99', '#66b3ff', '#ff9999'] 

ax1.bar(modelos, results_df['Accuracy'] * 100, color=colors)
ax1.set_title("Exactitud del Modelo (Accuracy %)", fontsize=13, fontweight='bold')
ax1.set_ylabel("Accuracy %")
ax1.set_ylim([70, 105])
for i, v in enumerate(results_df['Accuracy'] * 100):
    ax1.text(i, v + 1, f"{v:.2f}%", ha='center', fontweight='bold')

ax2.bar(modelos, results_df['InferenceTime_ms'], color=colors)
ax2.set_title("Tiempo de Inferencia CPU (ms/img)", fontsize=13, fontweight='bold')
ax2.set_ylabel("Milisegundos (ms)")
max_t = results_df['InferenceTime_ms'].max()
ax2.set_ylim([0, max_t * 1.3])
for i, v in enumerate(results_df['InferenceTime_ms']):
    ax2.text(i, v + (max_t * 0.05), f"{v:.1f} ms", ha='center', fontweight='bold')
ax2.text(0.5, 0.95, "↓ Menor es mejor", transform=ax2.transAxes, ha='center', bbox=dict(facecolor='white', alpha=0.5))
         
plt.tight_layout()
plt.savefig("comparacion_4_modelos.png", dpi=300, bbox_inches='tight')
print("✅ Grafica actualizada a comparacion_4_modelos.png")
