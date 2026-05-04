<?php

declare(strict_types=1);

final class View
{
    public static function render(string $title, callable $content, array $data = []): void
    {
        $user = Auth::user();
        $flashes = pull_flashes();
        extract($data, EXTR_SKIP);

        ?>
        <!doctype html>
        <html lang="es">
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1">
            <title><?= e($title) ?></title>
            <style>
                :root {
                    --bg: #f5efe6;
                    --panel: #fffaf3;
                    --ink: #2a211b;
                    --muted: #725f50;
                    --accent: #6f4e37;
                    --accent-2: #c48a3a;
                    --success: #2d7a54;
                    --danger: #a6392d;
                    --border: #e6d9ca;
                    --shadow: 0 18px 50px rgba(77, 53, 32, 0.12);
                }
                * { box-sizing: border-box; }
                body {
                    margin: 0;
                    font-family: "Segoe UI", Tahoma, sans-serif;
                    background:
                        radial-gradient(circle at top left, #f9dca9 0, transparent 28%),
                        radial-gradient(circle at bottom right, #d8b28b 0, transparent 22%),
                        linear-gradient(180deg, #f8f1e8 0%, #f2e6d6 100%);
                    color: var(--ink);
                }
                a { color: inherit; text-decoration: none; }
                .shell { min-height: 100vh; }
                .topbar {
                    display: flex;
                    justify-content: space-between;
                    align-items: center;
                    padding: 20px 28px;
                    background: rgba(255, 250, 243, 0.88);
                    backdrop-filter: blur(14px);
                    border-bottom: 1px solid rgba(111, 78, 55, 0.12);
                    position: sticky;
                    top: 0;
                    z-index: 10;
                }
                .brand h1 {
                    margin: 0;
                    font-size: 1.1rem;
                    letter-spacing: 0.08em;
                    text-transform: uppercase;
                }
                .brand p, .userbox span, .muted { color: var(--muted); }
                .brand p, .userbox span { margin: 4px 0 0; font-size: 0.92rem; }
                .userbox { display: flex; align-items: center; gap: 12px; }
                .layout {
                    max-width: 1200px;
                    margin: 0 auto;
                    padding: 28px;
                }
                .grid {
                    display: grid;
                    gap: 20px;
                }
                .grid.two { grid-template-columns: repeat(auto-fit, minmax(280px, 1fr)); }
                .grid.three { grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }
                .card {
                    background: var(--panel);
                    border: 1px solid var(--border);
                    border-radius: 24px;
                    box-shadow: var(--shadow);
                    padding: 22px;
                }
                .hero {
                    display: grid;
                    gap: 18px;
                    grid-template-columns: 1.4fr 0.8fr;
                    align-items: stretch;
                }
                .hero .card:first-child {
                    background: linear-gradient(135deg, rgba(111, 78, 55, 0.96), rgba(196, 138, 58, 0.95));
                    color: #fffaf3;
                }
                .hero h2, .section-title { margin-top: 0; }
                .section-title {
                    font-size: 1.15rem;
                    margin-bottom: 16px;
                }
                .stats {
                    display: grid;
                    gap: 12px;
                    grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
                }
                .stat {
                    padding: 16px;
                    border-radius: 18px;
                    background: rgba(255,255,255,0.75);
                    border: 1px solid rgba(255,255,255,0.35);
                    color: var(--ink);
                }
                .hero .stat { background: rgba(255,250,243,0.18); color: #fffaf3; }
                .stat strong {
                    display: block;
                    font-size: 1.7rem;
                    margin-bottom: 6px;
                }
                .toolbar {
                    display: flex;
                    justify-content: space-between;
                    align-items: center;
                    gap: 12px;
                    margin-bottom: 16px;
                    flex-wrap: wrap;
                }
                .btn, button {
                    border: 0;
                    border-radius: 14px;
                    padding: 11px 16px;
                    cursor: pointer;
                    font-weight: 700;
                    font-size: 0.94rem;
                }
                .btn-primary { background: var(--accent); color: #fff; }
                .btn-secondary { background: #eadac8; color: var(--ink); }
                .btn-success { background: var(--success); color: #fff; }
                .btn-danger { background: var(--danger); color: #fff; }
                .btn-block { width: 100%; }
                .stack { display: grid; gap: 14px; }
                label {
                    display: block;
                    font-size: 0.9rem;
                    font-weight: 700;
                    margin-bottom: 6px;
                }
                input, textarea, select {
                    width: 100%;
                    border: 1px solid var(--border);
                    border-radius: 14px;
                    padding: 12px 14px;
                    background: #fffdf9;
                    color: var(--ink);
                    font: inherit;
                }
                textarea { min-height: 110px; resize: vertical; }
                table {
                    width: 100%;
                    border-collapse: collapse;
                }
                th, td {
                    padding: 14px 12px;
                    border-bottom: 1px solid var(--border);
                    text-align: left;
                    vertical-align: top;
                }
                th { color: var(--muted); font-size: 0.84rem; text-transform: uppercase; letter-spacing: 0.06em; }
                .pill {
                    display: inline-flex;
                    padding: 6px 10px;
                    border-radius: 999px;
                    font-size: 0.78rem;
                    font-weight: 700;
                }
                .pill.ok { background: rgba(45, 122, 84, 0.12); color: var(--success); }
                .pill.warn { background: rgba(196, 138, 58, 0.18); color: #8d5c18; }
                .flash {
                    padding: 13px 16px;
                    border-radius: 16px;
                    margin-bottom: 16px;
                    font-weight: 600;
                }
                .flash.success { background: rgba(45, 122, 84, 0.12); color: var(--success); }
                .flash.error { background: rgba(166, 57, 45, 0.12); color: var(--danger); }
                .meta { color: var(--muted); font-size: 0.9rem; }
                .login-wrap {
                    min-height: 100vh;
                    display: grid;
                    place-items: center;
                    padding: 24px;
                }
                .login-card {
                    width: min(100%, 450px);
                    background: rgba(255, 250, 243, 0.96);
                    border: 1px solid rgba(111, 78, 55, 0.14);
                    border-radius: 28px;
                    box-shadow: var(--shadow);
                    padding: 28px;
                }
                .inline-form { display: inline; }
                .detector-shell {
                    display: grid;
                    gap: 18px;
                    grid-template-columns: 1.1fr 0.9fr;
                    align-items: start;
                }
                .camera-frame {
                    position: relative;
                    overflow: hidden;
                    border-radius: 22px;
                    background: #1a1511;
                    min-height: 320px;
                    border: 1px solid var(--border);
                }
                .camera-frame video,
                .camera-frame canvas,
                .camera-frame img {
                    width: 100%;
                    display: block;
                }
                .camera-placeholder {
                    display: grid;
                    place-items: center;
                    min-height: 320px;
                    color: #f1e2cf;
                    background:
                        linear-gradient(135deg, rgba(111,78,55,0.88), rgba(31,24,18,0.95)),
                        radial-gradient(circle at top left, rgba(196,138,58,0.45), transparent 30%);
                    text-align: center;
                    padding: 20px;
                }
                .detector-actions {
                    display: flex;
                    gap: 10px;
                    flex-wrap: wrap;
                }
                .preview-grid {
                    display: grid;
                    grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
                    gap: 16px;
                }
                .actions-row {
                    display: flex;
                    gap: 10px;
                    flex-wrap: wrap;
                    margin-top: 12px;
                }
                .thumb {
                    border: 1px solid var(--border);
                    border-radius: 18px;
                    overflow: hidden;
                    background: #fff;
                }
                .thumb img {
                    width: 100%;
                    display: block;
                    aspect-ratio: 4 / 3;
                    object-fit: cover;
                    background: #f1ebe3;
                }
                .thumb .meta {
                    padding: 10px 12px 14px;
                }
                .detail-grid {
                    display: grid;
                    grid-template-columns: 1.05fr 0.95fr;
                    gap: 20px;
                    align-items: start;
                }
                .detail-photo {
                    width: 100%;
                    display: block;
                    border-radius: 20px;
                    border: 1px solid var(--border);
                    background: #f1ebe3;
                }
                .detail-list {
                    display: grid;
                    gap: 12px;
                }
                .detail-item {
                    padding: 14px 16px;
                    border-radius: 16px;
                    background: #fffdf9;
                    border: 1px solid var(--border);
                }
                .detail-item strong {
                    display: block;
                    margin-bottom: 4px;
                }
                .overlay {
                    position: fixed;
                    inset: 0;
                    background: rgba(27, 20, 14, 0.68);
                    backdrop-filter: blur(5px);
                    display: none;
                    align-items: center;
                    justify-content: center;
                    padding: 24px;
                    z-index: 1000;
                }
                .overlay.show {
                    display: flex;
                }
                .overlay-card {
                    width: min(100%, 420px);
                    text-align: center;
                    background: var(--panel);
                    border: 1px solid var(--border);
                    border-radius: 24px;
                    box-shadow: var(--shadow);
                    padding: 28px;
                }
                .spinner {
                    width: 54px;
                    height: 54px;
                    margin: 0 auto 18px;
                    border: 5px solid rgba(111, 78, 55, 0.15);
                    border-top-color: var(--accent);
                    border-radius: 50%;
                    animation: spin 0.9s linear infinite;
                }
                @keyframes spin {
                    to { transform: rotate(360deg); }
                }
                @media (max-width: 860px) {
                    .hero { grid-template-columns: 1fr; }
                    .layout { padding: 18px; }
                    .topbar { padding: 18px; }
                    .detector-shell { grid-template-columns: 1fr; }
                    .detail-grid { grid-template-columns: 1fr; }
                }
            </style>
        </head>
        <body>
        <?php if ($user): ?>
            <div class="shell">
                <header class="topbar">
                    <div class="brand">
                        <h1>Sistema Cafetalero</h1>
                        <p>Control de productores y muestras con detector en Python</p>
                    </div>
                    <div class="userbox">
                        <span><?= e($user['full_name']) ?> · @<?= e($user['username']) ?></span>
                        <form method="post" action="/logout" class="inline-form">
                            <input type="hidden" name="_token" value="<?= e(csrf_token()) ?>">
                            <button class="btn-secondary" type="submit">Cerrar sesion</button>
                        </form>
                    </div>
                </header>
                <main class="layout">
                    <?php foreach ($flashes as $flash): ?>
                        <div class="flash <?= e($flash['type']) ?>"><?= e($flash['message']) ?></div>
                    <?php endforeach; ?>
                    <?php $content(); ?>
                </main>
            </div>
        <?php else: ?>
            <main class="login-wrap">
                <div class="login-card">
                    <?php foreach ($flashes as $flash): ?>
                        <div class="flash <?= e($flash['type']) ?>"><?= e($flash['message']) ?></div>
                    <?php endforeach; ?>
                    <?php $content(); ?>
                </div>
            </main>
        <?php endif; ?>
        </body>
        </html>
        <?php
    }
}
