<?php

declare(strict_types=1);

define('APP_ROOT', dirname(__DIR__, 2));
define('PROJECT_ROOT', dirname(APP_ROOT));
define('STORAGE_ROOT', APP_ROOT . DIRECTORY_SEPARATOR . 'storage');
define('DB_PATH', STORAGE_ROOT . DIRECTORY_SEPARATOR . 'coffee_system.sqlite');

if (!is_dir(STORAGE_ROOT)) {
    mkdir(STORAGE_ROOT, 0777, true);
}

$sessionDir = STORAGE_ROOT . DIRECTORY_SEPARATOR . 'sessions';
if (!is_dir($sessionDir)) {
    mkdir($sessionDir, 0777, true);
}
session_save_path($sessionDir);
@ini_set('max_execution_time', '300');
@set_time_limit(300);
@ini_set('memory_limit', '1024M');

if (session_status() === PHP_SESSION_NONE) {
    session_start();
}

date_default_timezone_set('America/Lima');

require_once __DIR__ . '/helpers.php';
require_once __DIR__ . '/Database.php';
require_once __DIR__ . '/Auth.php';
require_once __DIR__ . '/View.php';
require_once __DIR__ . '/PythonLauncher.php';

Database::initialize();
