<?php

declare(strict_types=1);

final class Database
{
    private static ?PDO $pdo = null;

    public static function connection(): PDO
    {
        if (self::$pdo === null) {
            $dir = dirname(DB_PATH);
            if (!is_dir($dir)) {
                mkdir($dir, 0777, true);
            }

            self::$pdo = new PDO('sqlite:' . DB_PATH);
            self::$pdo->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
            self::$pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE, PDO::FETCH_ASSOC);
            self::$pdo->exec('PRAGMA foreign_keys = ON');
        }

        return self::$pdo;
    }

    public static function initialize(): void
    {
        $pdo = self::connection();

        $pdo->exec(
            'CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                full_name TEXT NOT NULL,
                created_at TEXT NOT NULL
            )'
        );

        $pdo->exec(
            'CREATE TABLE IF NOT EXISTS producers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                document TEXT,
                phone TEXT,
                location TEXT,
                notes TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )'
        );

        $pdo->exec(
            'CREATE TABLE IF NOT EXISTS samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                producer_id INTEGER NOT NULL,
                sample_code TEXT NOT NULL,
                taken_at TEXT NOT NULL,
                status TEXT NOT NULL,
                sano_count INTEGER NOT NULL DEFAULT 0,
                broca_count INTEGER NOT NULL DEFAULT 0,
                coco_count INTEGER NOT NULL DEFAULT 0,
                confidence_avg REAL,
                notes TEXT,
                detector_opened INTEGER NOT NULL DEFAULT 0,
                detection_output_path TEXT,
                preview_image_path TEXT,
                detection_source TEXT,
                completed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (producer_id) REFERENCES producers(id) ON DELETE CASCADE
            )'
        );

        self::ensureColumn($pdo, 'samples', 'detection_output_path', 'TEXT');
        self::ensureColumn($pdo, 'samples', 'preview_image_path', 'TEXT');
        self::ensureColumn($pdo, 'samples', 'detection_source', 'TEXT');
        self::ensureColumn($pdo, 'samples', 'completed_at', 'TEXT');

        $exists = $pdo->query("SELECT COUNT(*) FROM users WHERE username = 'admin'")->fetchColumn();
        if ((int) $exists === 0) {
            $stmt = $pdo->prepare(
                'INSERT INTO users (username, password_hash, full_name, created_at)
                 VALUES (:username, :password_hash, :full_name, :created_at)'
            );
            $stmt->execute([
                ':username' => 'admin',
                ':password_hash' => password_hash('admin123', PASSWORD_DEFAULT),
                ':full_name' => 'Administrador',
                ':created_at' => (new DateTimeImmutable())->format(DATE_ATOM),
            ]);
        }
    }

    private static function ensureColumn(PDO $pdo, string $table, string $column, string $definition): void
    {
        $stmt = $pdo->query("PRAGMA table_info($table)");
        $columns = $stmt ? $stmt->fetchAll() : [];

        foreach ($columns as $existing) {
            if (($existing['name'] ?? null) === $column) {
                return;
            }
        }

        $pdo->exec("ALTER TABLE $table ADD COLUMN $column $definition");
    }
}
