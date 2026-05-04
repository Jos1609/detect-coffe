<?php

declare(strict_types=1);

function redirect(string $path): never
{
    header('Location: ' . $path);
    exit;
}

function e(?string $value): string
{
    return htmlspecialchars((string) $value, ENT_QUOTES, 'UTF-8');
}

function current_path(): string
{
    return parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/';
}

function flash(string $type, string $message): void
{
    $_SESSION['flash'][] = [
        'type' => $type,
        'message' => $message,
    ];
}

function pull_flashes(): array
{
    $messages = $_SESSION['flash'] ?? [];
    unset($_SESSION['flash']);

    return $messages;
}

function old(string $key, string $default = ''): string
{
    return $_SESSION['old'][$key] ?? $default;
}

function set_old(array $data): void
{
    $_SESSION['old'] = $data;
}

function clear_old(): void
{
    unset($_SESSION['old']);
}

function csrf_token(): string
{
    if (!isset($_SESSION['csrf_token'])) {
        $_SESSION['csrf_token'] = bin2hex(random_bytes(32));
    }

    return $_SESSION['csrf_token'];
}

function verify_csrf(): void
{
    $token = $_POST['_token'] ?? '';

    if (!hash_equals($_SESSION['csrf_token'] ?? '', $token)) {
        http_response_code(419);
        exit('Token CSRF invalido.');
    }
}

function require_auth(): void
{
    if (!Auth::check()) {
        flash('error', 'Inicia sesion para continuar.');
        redirect('/login');
    }
}

function post_value(string $key): string
{
    return trim((string) ($_POST[$key] ?? ''));
}

function format_datetime(?string $value): string
{
    if (!$value) {
        return '-';
    }

    $date = new DateTimeImmutable($value);
    return $date->format('d/m/Y h:i A');
}

function format_number(mixed $value): string
{
    if ($value === null || $value === '') {
        return '-';
    }

    return number_format((float) $value, 2);
}

function public_storage_relative(?string $absolutePath): ?string
{
    if (!$absolutePath) {
        return null;
    }

    $real = realpath($absolutePath);
    $storage = realpath(STORAGE_ROOT);
    if (!$real || !$storage) {
        return null;
    }

    if (stripos($real, $storage) !== 0) {
        return null;
    }

    return ltrim(str_replace('\\', '/', substr($real, strlen($storage))), '/');
}
