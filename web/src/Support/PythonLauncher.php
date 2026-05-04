<?php

declare(strict_types=1);

final class PythonLauncher
{
    public static function resolvePython(): ?string
    {
        $candidates = [];

        if (!empty($_ENV['PYTHON_BIN'])) {
            $candidates[] = (string) $_ENV['PYTHON_BIN'];
        }

        $candidates = array_merge($candidates, [
            'C:\\Users\\71139\\AppData\\Local\\Programs\\Python\\Python312\\python.exe',
            'python',
            'py',
        ]);

        foreach ($candidates as $candidate) {
            $command = 'powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ' .
                escapeshellarg("if (Get-Command '$candidate' -ErrorAction SilentlyContinue) { Write-Output (Get-Command '$candidate').Source }");
            $output = [];
            $code = 0;
            exec($command, $output, $code);
            $resolved = trim(implode(PHP_EOL, $output));
            if ($code === 0 && $resolved !== '') {
                return $resolved;
            }
        }

        return null;
    }

    public static function runWebDetection(
        int $sampleId,
        string $sampleCode,
        string $producerName,
        string $inputImage,
        string $outputJson,
        string $outputImage,
        string $source = 'web'
    ): array {
        $python = self::resolvePython();
        if (!$python) {
            return [
                'ok' => false,
                'output' => 'No se encontro Python en el sistema.',
                'python_path' => null,
                'command' => null,
            ];
        }

        $script = PROJECT_ROOT . DIRECTORY_SEPARATOR . 'detect_web.py';
        $command = [
            $python,
            $script,
            '--input', $inputImage,
            '--output-json', $outputJson,
            '--output-image', $outputImage,
            '--sample-id', (string) $sampleId,
            '--sample-code', $sampleCode,
            '--producer-name', $producerName,
            '--source', $source,
        ];

        $descriptors = [
            0 => ['pipe', 'r'],
            1 => ['pipe', 'w'],
            2 => ['pipe', 'w'],
        ];

        $previousYoloConfig = getenv('YOLO_CONFIG_DIR');
        putenv('YOLO_CONFIG_DIR=' . STORAGE_ROOT);
        $process = proc_open($command, $descriptors, $pipes, PROJECT_ROOT);

        if (!is_resource($process)) {
            if ($previousYoloConfig !== false) {
                putenv('YOLO_CONFIG_DIR=' . $previousYoloConfig);
            } else {
                putenv('YOLO_CONFIG_DIR');
            }
            return [
                'ok' => false,
                'output' => 'No se pudo iniciar el proceso Python.',
                'python_path' => $python,
                'command' => json_encode($command, JSON_UNESCAPED_UNICODE),
            ];
        }

        fclose($pipes[0]);
        $stdout = stream_get_contents($pipes[1]);
        fclose($pipes[1]);
        $stderr = stream_get_contents($pipes[2]);
        fclose($pipes[2]);
        $exitCode = proc_close($process);
        if ($previousYoloConfig !== false) {
            putenv('YOLO_CONFIG_DIR=' . $previousYoloConfig);
        } else {
            putenv('YOLO_CONFIG_DIR');
        }

        $combinedOutput = trim($stdout . PHP_EOL . $stderr);
        self::writeLog([
            'sample_id' => $sampleId,
            'exit_code' => $exitCode,
            'python' => $python,
            'output_json' => $outputJson,
            'output_image' => $outputImage,
            'stdout' => trim($stdout),
            'stderr' => trim($stderr),
            'exists_json' => is_file($outputJson),
            'exists_image' => is_file($outputImage),
            'timestamp' => (new DateTimeImmutable())->format(DATE_ATOM),
        ]);

        return [
            'ok' => $exitCode === 0 && is_file($outputJson),
            'output' => $combinedOutput,
            'python_path' => $python,
            'command' => json_encode($command, JSON_UNESCAPED_UNICODE),
        ];
    }

    private static function writeLog(array $payload): void
    {
        $dir = STORAGE_ROOT . DIRECTORY_SEPARATOR . 'logs';
        if (!is_dir($dir)) {
            mkdir($dir, 0777, true);
        }

        $line = json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        file_put_contents($dir . DIRECTORY_SEPARATOR . 'detection.log', $line . PHP_EOL, FILE_APPEND);
    }
}
