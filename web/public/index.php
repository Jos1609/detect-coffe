<?php

declare(strict_types=1);

require_once dirname(__DIR__) . '/src/Support/bootstrap.php';

$pdo = Database::connection();
$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$path = rtrim(current_path(), '/') ?: '/';

$findProducer = static function (int $id) use ($pdo): ?array {
    $stmt = $pdo->prepare(
        'SELECT p.*,
                COUNT(s.id) AS sample_count,
                MAX(s.taken_at) AS last_sample_at
         FROM producers p
         LEFT JOIN samples s ON s.producer_id = p.id
         WHERE p.id = :id
         GROUP BY p.id'
    );
    $stmt->execute([':id' => $id]);
    $producer = $stmt->fetch();

    return $producer ?: null;
};

$producerSamples = static function (int $producerId) use ($pdo): array {
    $stmt = $pdo->prepare(
        'SELECT *
         FROM samples
         WHERE producer_id = :producer_id
         ORDER BY datetime(taken_at) DESC, id DESC'
    );
    $stmt->execute([':producer_id' => $producerId]);
    return $stmt->fetchAll();
};

$findSample = static function (int $sampleId) use ($pdo): ?array {
    $stmt = $pdo->prepare(
        'SELECT s.*, p.name AS producer_name
         FROM samples s
         INNER JOIN producers p ON p.id = s.producer_id
         WHERE s.id = :id
         LIMIT 1'
    );
    $stmt->execute([':id' => $sampleId]);
    $sample = $stmt->fetch();

    return $sample ?: null;
};

$generateSampleCode = static function (int $producerId, int $sampleId): string {
    return sprintf('P%03d-M%04d', $producerId, $sampleId);
};

if ($path === '/login' && $method === 'GET') {
    if (Auth::check()) {
        redirect('/');
    }

    View::render('Login', static function (): void {
        ?>
        <div class="stack">
            <div>
                <h2 style="margin:0 0 8px;">Ingreso al sistema</h2>
                <p class="muted" style="margin:0;">Administra productores y procesa muestras de cafe directamente desde la web.</p>
            </div>
            <form method="post" action="/login" class="stack">
                <input type="hidden" name="_token" value="<?= e(csrf_token()) ?>">
                <div>
                    <label for="username">Usuario</label>
                    <input id="username" name="username" required value="<?= e(old('username')) ?>">
                </div>
                <div>
                    <label for="password">Contrasena</label>
                    <input id="password" name="password" type="password" required>
                </div>
                <button class="btn btn-primary btn-block" type="submit">Entrar</button>
            </form>
            <div class="card" style="padding:16px;">
                <strong>Acceso inicial</strong>
                <p class="meta" style="margin:8px 0 0;">Usuario: <code>admin</code> · Contrasena: <code>admin123</code></p>
            </div>
        </div>
        <?php
    });
    exit;
}

if ($path === '/login' && $method === 'POST') {
    verify_csrf();
    $username = post_value('username');
    $password = (string) ($_POST['password'] ?? '');
    set_old(['username' => $username]);

    if (Auth::attempt($username, $password)) {
        clear_old();
        flash('success', 'Sesion iniciada correctamente.');
        redirect('/');
    }

    flash('error', 'Usuario o contrasena incorrectos.');
    redirect('/login');
}

if ($path === '/logout' && $method === 'POST') {
    verify_csrf();
    Auth::logout();
    flash('success', 'Sesion cerrada.');
    redirect('/login');
}

require_auth();

if ($path === '/sample/image' && $method === 'GET') {
    $id = (int) ($_GET['id'] ?? 0);
    $stmt = $pdo->prepare('SELECT preview_image_path FROM samples WHERE id = :id LIMIT 1');
    $stmt->execute([':id' => $id]);
    $sample = $stmt->fetch();
    $file = $sample['preview_image_path'] ?? null;

    if (!$file || !is_file($file)) {
        http_response_code(404);
        exit('Imagen no encontrada');
    }

    $mime = mime_content_type($file) ?: 'image/jpeg';
    header('Content-Type: ' . $mime);
    readfile($file);
    exit;
}

if ($path === '/sample/show' && $method === 'GET') {
    $id = (int) ($_GET['id'] ?? 0);
    $sample = $findSample($id);
    if (!$sample) {
        flash('error', 'Muestra no encontrada.');
        redirect('/');
    }

    $decoded = [];
    $outputPath = $sample['detection_output_path'] ?? null;
    if ($outputPath && is_file($outputPath)) {
        $decoded = json_decode((string) file_get_contents($outputPath), true) ?: [];
    }

    View::render('Detalle de muestra', static function () use ($sample, $decoded): void {
        $counts = $decoded['counts'] ?? [];
        ?>
        <section class="card">
            <div class="toolbar">
                <div>
                    <h2 class="section-title" style="margin-bottom:4px;">Detalle de muestra <?= e($sample['sample_code']) ?></h2>
                    <div class="meta"><?= e($sample['producer_name']) ?> · <?= e(format_datetime($sample['taken_at'])) ?></div>
                </div>
                <div class="actions-row">
                    <a class="btn btn-secondary" href="/producer/show?id=<?= (int) $sample['producer_id'] ?>">Volver al historial</a>
                </div>
            </div>

            <div class="detail-grid">
                <div>
                    <?php if (!empty($sample['preview_image_path']) && is_file($sample['preview_image_path'])): ?>
                        <img class="detail-photo" src="/sample/image?id=<?= (int) $sample['id'] ?>" alt="Muestra <?= e($sample['sample_code']) ?>">
                    <?php else: ?>
                        <div class="camera-placeholder" style="min-height:360px;">Sin imagen procesada</div>
                    <?php endif; ?>
                </div>

                <div class="detail-list">
                    <div class="detail-item">
                        <strong>Estado</strong>
                        <span class="pill <?= ($sample['status'] ?? '') === 'procesada' ? 'ok' : 'warn' ?>"><?= e(ucfirst((string) $sample['status'])) ?></span>
                    </div>
                    <div class="detail-item">
                        <strong>Conteo principal</strong>
                        <div>Sano: <?= (int) $sample['sano_count'] ?></div>
                        <div>Broca: <?= (int) $sample['broca_count'] ?></div>
                        <div>Coco: <?= (int) $sample['coco_count'] ?></div>
                    </div>
                    <div class="detail-item">
                        <strong>Confianza promedio</strong>
                        <div><?= $sample['confidence_avg'] !== null ? e(format_number($sample['confidence_avg'])) . '%' : '-' ?></div>
                    </div>
                    <div class="detail-item">
                        <strong>Origen</strong>
                        <div><?= e((string) ($sample['detection_source'] ?: '-')) ?></div>
                    </div>
                    <div class="detail-item">
                        <strong>Conteo devuelto por Python</strong>
                        <div>Sano: <?= (int) ($counts['sano'] ?? $sample['sano_count']) ?></div>
                        <div>Broca: <?= (int) ($counts['con_broca'] ?? $sample['broca_count']) ?></div>
                        <div>Coco: <?= (int) ($counts['coco'] ?? $sample['coco_count']) ?></div>
                    </div>
                    <div class="detail-item">
                        <strong>Salida JSON</strong>
                        <div class="meta"><?= e((string) ($sample['detection_output_path'] ?: 'No disponible')) ?></div>
                    </div>
                    <div class="detail-item">
                        <strong>Notas</strong>
                        <div><?= nl2br(e((string) ($sample['notes'] ?: 'Sin notas.'))) ?></div>
                    </div>
                </div>
            </div>
        </section>
        <?php
    });
    exit;
}

if ($path === '/' && $method === 'GET') {
    $producers = $pdo->query(
        'SELECT p.*,
                COUNT(s.id) AS sample_count,
                MAX(s.taken_at) AS last_sample_at
         FROM producers p
         LEFT JOIN samples s ON s.producer_id = p.id
         GROUP BY p.id
         ORDER BY p.name ASC'
    )->fetchAll();

    $summary = $pdo->query(
        'SELECT
            COUNT(*) AS total_samples,
            SUM(sano_count) AS total_sano,
            SUM(broca_count) AS total_broca,
            SUM(coco_count) AS total_coco
         FROM samples'
    )->fetch() ?: [];

    View::render('Panel principal', static function () use ($producers, $summary): void {
        ?>
        <section class="hero">
            <div class="card">
                <h2>Control de productores y muestras</h2>
                <p>La deteccion ahora se hace dentro de la web: puedes usar la camara del navegador o subir una imagen para guardar la muestra con sus conteos reales.</p>
                <div class="stats">
                    <div class="stat">
                        <strong><?= count($producers) ?></strong>
                        <span>Productores registrados</span>
                    </div>
                    <div class="stat">
                        <strong><?= (int) ($summary['total_samples'] ?? 0) ?></strong>
                        <span>Muestras acumuladas</span>
                    </div>
                    <div class="stat">
                        <strong><?= (int) ($summary['total_broca'] ?? 0) ?></strong>
                        <span>Granos con broca</span>
                    </div>
                </div>
            </div>
            <div class="card">
                <h3 class="section-title">Resumen rapido</h3>
                <div class="stack">
                    <div><strong><?= (int) ($summary['total_sano'] ?? 0) ?></strong><div class="meta">Conteo sano</div></div>
                    <div><strong><?= (int) ($summary['total_coco'] ?? 0) ?></strong><div class="meta">Conteo coco</div></div>
                    <div><strong>Motor Python</strong><div class="meta">La web manda la imagen y Python devuelve el resultado</div></div>
                </div>
            </div>
        </section>

        <section class="card" style="margin-top:20px;">
            <div class="toolbar">
                <div>
                    <h3 class="section-title" style="margin-bottom:4px;">Lista principal de productores</h3>
                    <div class="meta">Crea, edita y entra a revisar el historial de muestras.</div>
                </div>
                <a class="btn btn-primary" href="/producer/create">Nuevo productor</a>
            </div>
            <?php if (!$producers): ?>
                <p class="muted">Todavia no hay productores registrados.</p>
            <?php else: ?>
                <table>
                    <thead>
                        <tr>
                            <th>Productor</th>
                            <th>Ubicacion</th>
                            <th>Muestras</th>
                            <th>Ultima muestra</th>
                            <th>Acciones</th>
                        </tr>
                    </thead>
                    <tbody>
                    <?php foreach ($producers as $producer): ?>
                        <tr>
                            <td>
                                <strong><?= e($producer['name']) ?></strong>
                                <div class="meta"><?= e($producer['document'] ?: 'Sin documento') ?></div>
                            </td>
                            <td><?= e($producer['location'] ?: 'Sin ubicacion') ?></td>
                            <td><?= (int) $producer['sample_count'] ?></td>
                            <td><?= e(format_datetime($producer['last_sample_at'])) ?></td>
                            <td>
                                <a class="btn btn-secondary" href="/producer/show?id=<?= (int) $producer['id'] ?>">Ver historial</a>
                                <a class="btn btn-primary" href="/producer/edit?id=<?= (int) $producer['id'] ?>">Editar</a>
                            </td>
                        </tr>
                    <?php endforeach; ?>
                    </tbody>
                </table>
            <?php endif; ?>
        </section>
        <?php
    });
    exit;
}

if ($path === '/producer/create' && $method === 'GET') {
    View::render('Nuevo productor', static function (): void {
        ?>
        <section class="card">
            <div class="toolbar">
                <div>
                    <h2 class="section-title">Registrar productor</h2>
                    <div class="meta">Crea una ficha nueva para empezar a guardar su historial.</div>
                </div>
                <a class="btn btn-secondary" href="/">Volver</a>
            </div>
            <form method="post" action="/producer/save" class="grid two">
                <input type="hidden" name="_token" value="<?= e(csrf_token()) ?>">
                <div>
                    <label>Nombre completo</label>
                    <input name="name" required value="<?= e(old('name')) ?>">
                </div>
                <div>
                    <label>DNI o codigo</label>
                    <input name="document" value="<?= e(old('document')) ?>">
                </div>
                <div>
                    <label>Telefono</label>
                    <input name="phone" value="<?= e(old('phone')) ?>">
                </div>
                <div>
                    <label>Ubicacion</label>
                    <input name="location" value="<?= e(old('location')) ?>">
                </div>
                <div style="grid-column:1 / -1;">
                    <label>Observaciones</label>
                    <textarea name="notes"><?= e(old('notes')) ?></textarea>
                </div>
                <div style="grid-column:1 / -1;">
                    <button class="btn btn-primary" type="submit">Guardar productor</button>
                </div>
            </form>
        </section>
        <?php
    });
    exit;
}

if ($path === '/producer/edit' && $method === 'GET') {
    $id = (int) ($_GET['id'] ?? 0);
    $producer = $findProducer($id);
    if (!$producer) {
        flash('error', 'Productor no encontrado.');
        redirect('/');
    }

    View::render('Editar productor', static function () use ($producer): void {
        ?>
        <section class="card">
            <div class="toolbar">
                <div>
                    <h2 class="section-title">Editar productor</h2>
                    <div class="meta">Actualiza la informacion principal sin perder el historial.</div>
                </div>
                <a class="btn btn-secondary" href="/producer/show?id=<?= (int) $producer['id'] ?>">Volver a la ficha</a>
            </div>
            <form method="post" action="/producer/save" class="grid two">
                <input type="hidden" name="_token" value="<?= e(csrf_token()) ?>">
                <input type="hidden" name="id" value="<?= (int) $producer['id'] ?>">
                <div>
                    <label>Nombre completo</label>
                    <input name="name" required value="<?= e($producer['name']) ?>">
                </div>
                <div>
                    <label>DNI o codigo</label>
                    <input name="document" value="<?= e($producer['document']) ?>">
                </div>
                <div>
                    <label>Telefono</label>
                    <input name="phone" value="<?= e($producer['phone']) ?>">
                </div>
                <div>
                    <label>Ubicacion</label>
                    <input name="location" value="<?= e($producer['location']) ?>">
                </div>
                <div style="grid-column:1 / -1;">
                    <label>Observaciones</label>
                    <textarea name="notes"><?= e($producer['notes']) ?></textarea>
                </div>
                <div style="grid-column:1 / -1;">
                    <button class="btn btn-primary" type="submit">Actualizar productor</button>
                </div>
            </form>
        </section>
        <?php
    });
    exit;
}

if ($path === '/producer/save' && $method === 'POST') {
    verify_csrf();

    $id = (int) ($_POST['id'] ?? 0);
    $payload = [
        ':name' => post_value('name'),
        ':document' => post_value('document'),
        ':phone' => post_value('phone'),
        ':location' => post_value('location'),
        ':notes' => post_value('notes'),
        ':updated_at' => (new DateTimeImmutable())->format(DATE_ATOM),
    ];

    set_old([
        'name' => $payload[':name'],
        'document' => $payload[':document'],
        'phone' => $payload[':phone'],
        'location' => $payload[':location'],
        'notes' => $payload[':notes'],
    ]);

    if ($payload[':name'] === '') {
        flash('error', 'El nombre del productor es obligatorio.');
        redirect($id > 0 ? '/producer/edit?id=' . $id : '/producer/create');
    }

    if ($id > 0) {
        $stmt = $pdo->prepare(
            'UPDATE producers
             SET name = :name, document = :document, phone = :phone, location = :location, notes = :notes, updated_at = :updated_at
             WHERE id = :id'
        );
        $stmt->execute($payload + [':id' => $id]);
        clear_old();
        flash('success', 'Productor actualizado.');
        redirect('/producer/show?id=' . $id);
    }

    $stmt = $pdo->prepare(
        'INSERT INTO producers (name, document, phone, location, notes, created_at, updated_at)
         VALUES (:name, :document, :phone, :location, :notes, :created_at, :updated_at)'
    );
    $stmt->execute($payload + [':created_at' => $payload[':updated_at']]);
    clear_old();
    flash('success', 'Productor creado correctamente.');
    redirect('/producer/show?id=' . (int) $pdo->lastInsertId());
}

if ($path === '/producer/show' && $method === 'GET') {
    $id = (int) ($_GET['id'] ?? 0);
    $producer = $findProducer($id);
    if (!$producer) {
        flash('error', 'Productor no encontrado.');
        redirect('/');
    }

    $samples = $producerSamples($id);
    $aggregates = $pdo->prepare(
        'SELECT
            COUNT(*) AS total_samples,
            SUM(sano_count) AS total_sano,
            SUM(broca_count) AS total_broca,
            SUM(coco_count) AS total_coco
         FROM samples
         WHERE producer_id = :producer_id'
    );
    $aggregates->execute([':producer_id' => $id]);
    $totals = $aggregates->fetch() ?: [];

    View::render('Ficha del productor', static function () use ($producer, $samples, $totals): void {
        ?>
        <section class="hero">
            <div class="card">
                <h2><?= e($producer['name']) ?></h2>
                <p class="meta"><?= e($producer['document'] ?: 'Sin documento') ?> · <?= e($producer['phone'] ?: 'Sin telefono') ?> · <?= e($producer['location'] ?: 'Sin ubicacion') ?></p>
                <p><?= nl2br(e($producer['notes'] ?: 'Sin observaciones registradas.')) ?></p>
                <div class="stats">
                    <div class="stat">
                        <strong><?= (int) ($totals['total_samples'] ?? 0) ?></strong>
                        <span>Muestras historicas</span>
                    </div>
                    <div class="stat">
                        <strong><?= (int) ($totals['total_broca'] ?? 0) ?></strong>
                        <span>Broca detectada</span>
                    </div>
                    <div class="stat">
                        <strong><?= e(format_datetime($producer['last_sample_at'])) ?></strong>
                        <span>Ultima muestra</span>
                    </div>
                </div>
            </div>
            <div class="card">
                <h3 class="section-title">Acciones</h3>
                <div class="stack">
                    <a class="btn btn-primary" href="/producer/edit?id=<?= (int) $producer['id'] ?>">Editar productor</a>
                    <a class="btn btn-secondary" href="/">Volver al panel</a>
                    <div class="meta">La nueva muestra se procesa dentro de esta misma pagina, sin abrir ventanas externas.</div>
                </div>
            </div>
        </section>

        <section class="card" style="margin-top:20px;">
            <div class="toolbar">
                <div>
                    <h3 class="section-title" style="margin-bottom:4px;">Detector web de nueva muestra</h3>
                    <div class="meta">Usa la camara del navegador o sube una imagen. El sistema guarda la muestra con el resultado del modelo.</div>
                </div>
            </div>

            <div class="detector-shell">
                <div class="camera-frame">
                    <video id="cameraVideo" autoplay playsinline style="display:none;"></video>
                    <canvas id="captureCanvas" style="display:none;"></canvas>
                    <img id="uploadPreview" alt="Vista previa" style="display:none;">
                    <div id="cameraPlaceholder" class="camera-placeholder">
                        <div>
                            <strong style="display:block; font-size:1.1rem; margin-bottom:8px;">Camara lista para el detector</strong>
                            <div>Activa la camara o sube una foto del cafe sobre fondo claro.</div>
                        </div>
                    </div>
                </div>

                <form method="post" action="/sample/detect-web" enctype="multipart/form-data" class="stack" id="detectForm">
                    <input type="hidden" name="_token" value="<?= e(csrf_token()) ?>">
                    <input type="hidden" name="producer_id" value="<?= (int) $producer['id'] ?>">
                    <input type="hidden" name="captured_image" id="capturedImage">
                    <input type="hidden" name="image_source" id="imageSource" value="webcam">

                    <div class="detector-actions">
                        <button type="button" class="btn btn-secondary" id="startCameraBtn">Activar camara</button>
                        <button type="button" class="btn btn-primary" id="captureBtn">Capturar foto</button>
                    </div>

                    <div>
                        <label for="image_file">O subir imagen</label>
                        <input id="image_file" type="file" name="image_file" accept="image/*">
                    </div>

                    <div>
                        <label for="sample_notes">Notas de la muestra</label>
                        <textarea id="sample_notes" name="notes" placeholder="Comentario opcional sobre esta muestra"></textarea>
                    </div>

                    <button class="btn btn-success" type="submit" id="detectSubmitBtn">Procesar y guardar muestra</button>
                </form>
            </div>
        </section>

        <section class="card" style="margin-top:20px;">
            <h3 class="section-title">Historial de muestras</h3>
            <?php if (!$samples): ?>
                <p class="muted">Aun no se registran muestras para este productor.</p>
            <?php else: ?>
                <div class="preview-grid">
                    <?php foreach ($samples as $sample): ?>
                        <div class="thumb">
                            <?php if (!empty($sample['preview_image_path']) && is_file($sample['preview_image_path'])): ?>
                                <img src="/sample/image?id=<?= (int) $sample['id'] ?>" alt="Muestra <?= e($sample['sample_code']) ?>">
                            <?php else: ?>
                                <div class="camera-placeholder" style="min-height:180px;">Sin imagen procesada</div>
                            <?php endif; ?>
                            <div class="meta">
                                <strong style="display:block; color:#2a211b; margin-bottom:6px;"><?= e($sample['sample_code']) ?></strong>
                                <div><?= e(format_datetime($sample['taken_at'])) ?></div>
                                <div>Estado: <?= e(ucfirst($sample['status'])) ?></div>
                                <div>Sano: <?= (int) $sample['sano_count'] ?> · Broca: <?= (int) $sample['broca_count'] ?> · Coco: <?= (int) $sample['coco_count'] ?></div>
                                <div>Confianza: <?= $sample['confidence_avg'] !== null ? e(format_number($sample['confidence_avg'])) . '%' : '-' ?></div>
                                <div class="actions-row">
                                    <a class="btn btn-secondary" href="/sample/show?id=<?= (int) $sample['id'] ?>">Ver detalle</a>
                                </div>
                            </div>
                        </div>
                    <?php endforeach; ?>
                </div>
            <?php endif; ?>
        </section>

        <div class="overlay" id="processingOverlay" aria-hidden="true">
            <div class="overlay-card">
                <div class="spinner"></div>
                <h3 style="margin:0 0 8px;">Procesando muestra</h3>
                <p class="meta" style="margin:0;">Python esta analizando la imagen. Espera un momento y evita hacer mas clics.</p>
            </div>
        </div>

        <script>
            (function () {
                const startBtn = document.getElementById('startCameraBtn');
                const captureBtn = document.getElementById('captureBtn');
                const video = document.getElementById('cameraVideo');
                const canvas = document.getElementById('captureCanvas');
                const uploadPreview = document.getElementById('uploadPreview');
                const placeholder = document.getElementById('cameraPlaceholder');
                const hiddenInput = document.getElementById('capturedImage');
                const sourceInput = document.getElementById('imageSource');
                const fileInput = document.getElementById('image_file');
                const form = document.getElementById('detectForm');
                const submitBtn = document.getElementById('detectSubmitBtn');
                const overlay = document.getElementById('processingOverlay');
                let stream = null;
                let submitting = false;

                startBtn?.addEventListener('click', async function () {
                    try {
                        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' }, audio: false });
                        video.srcObject = stream;
                        video.style.display = 'block';
                        canvas.style.display = 'none';
                        uploadPreview.style.display = 'none';
                        placeholder.style.display = 'none';
                        hiddenInput.value = '';
                        sourceInput.value = 'webcam';
                    } catch (error) {
                        alert('No se pudo activar la camara del navegador.');
                    }
                });

                captureBtn?.addEventListener('click', function () {
                    if (!video.srcObject) {
                        alert('Primero activa la camara.');
                        return;
                    }
                    const width = video.videoWidth || 1280;
                    const height = video.videoHeight || 720;
                    canvas.width = width;
                    canvas.height = height;
                    const ctx = canvas.getContext('2d');
                    ctx.drawImage(video, 0, 0, width, height);
                    hiddenInput.value = canvas.toDataURL('image/jpeg', 0.95);
                    canvas.style.display = 'block';
                    video.style.display = 'none';
                    uploadPreview.style.display = 'none';
                    sourceInput.value = 'webcam';
                    if (stream) {
                        stream.getTracks().forEach(track => track.stop());
                        stream = null;
                    }
                });

                fileInput?.addEventListener('change', function () {
                    if (fileInput.files && fileInput.files.length > 0) {
                        hiddenInput.value = '';
                        sourceInput.value = 'upload';
                        const file = fileInput.files[0];
                        const reader = new FileReader();
                        reader.onload = function (event) {
                            uploadPreview.src = event.target?.result || '';
                            uploadPreview.style.display = 'block';
                            video.style.display = 'none';
                            canvas.style.display = 'none';
                            placeholder.style.display = 'none';
                            if (stream) {
                                stream.getTracks().forEach(track => track.stop());
                                stream = null;
                            }
                        };
                        reader.readAsDataURL(file);
                    }
                });

                form?.addEventListener('submit', function (event) {
                    if (submitting) {
                        event.preventDefault();
                        return;
                    }

                    const hasCaptured = hiddenInput.value.trim() !== '';
                    const hasUpload = !!(fileInput.files && fileInput.files.length > 0);
                    if (!hasCaptured && !hasUpload) {
                        event.preventDefault();
                        alert('Primero captura una foto o sube una imagen.');
                        return;
                    }

                    submitting = true;
                    submitBtn?.setAttribute('disabled', 'disabled');
                    if (submitBtn) {
                        submitBtn.textContent = 'Procesando...';
                    }
                    [startBtn, captureBtn].forEach(function (element) {
                        if (element) {
                            element.setAttribute('disabled', 'disabled');
                        }
                    });
                    overlay?.classList.add('show');
                    overlay?.setAttribute('aria-hidden', 'false');
                });
            })();
        </script>
        <?php
    });
    exit;
}

if ($path === '/sample/detect-web' && $method === 'POST') {
    verify_csrf();

    $producerId = (int) ($_POST['producer_id'] ?? 0);
    $producer = $findProducer($producerId);
    if (!$producer) {
        flash('error', 'Productor no encontrado.');
        redirect('/');
    }

    $uploadsDir = STORAGE_ROOT . DIRECTORY_SEPARATOR . 'uploads';
    $resultsDir = STORAGE_ROOT . DIRECTORY_SEPARATOR . 'detections';
    if (!is_dir($uploadsDir)) {
        mkdir($uploadsDir, 0777, true);
    }
    if (!is_dir($resultsDir)) {
        mkdir($resultsDir, 0777, true);
    }

    $now = (new DateTimeImmutable())->format(DATE_ATOM);
    $stmt = $pdo->prepare(
        'INSERT INTO samples (
            producer_id, sample_code, taken_at, status, sano_count, broca_count, coco_count,
            confidence_avg, notes, detector_opened, detection_output_path, preview_image_path,
            detection_source, completed_at, created_at, updated_at
        ) VALUES (
            :producer_id, :sample_code, :taken_at, :status, 0, 0, 0,
            NULL, :notes, 1, NULL, NULL,
            NULL, NULL, :created_at, :updated_at
        )'
    );
    $stmt->execute([
        ':producer_id' => $producerId,
        ':sample_code' => 'pendiente',
        ':taken_at' => $now,
        ':status' => 'procesando',
        ':notes' => post_value('notes'),
        ':created_at' => $now,
        ':updated_at' => $now,
    ]);

    $sampleId = (int) $pdo->lastInsertId();
    $sampleCode = $generateSampleCode($producerId, $sampleId);
    $inputImage = $uploadsDir . DIRECTORY_SEPARATOR . 'sample_' . $sampleId . '.jpg';
    $outputJson = $resultsDir . DIRECTORY_SEPARATOR . 'sample_' . $sampleId . '.json';
    $outputImage = $resultsDir . DIRECTORY_SEPARATOR . 'sample_' . $sampleId . '.jpg';
    $source = post_value('image_source') ?: 'web';

    $imageSaved = false;
    $capturedImage = (string) ($_POST['captured_image'] ?? '');
    if ($capturedImage !== '' && str_starts_with($capturedImage, 'data:image/')) {
        [, $payload] = explode(',', $capturedImage, 2);
        $binary = base64_decode($payload, true);
        if ($binary !== false) {
            file_put_contents($inputImage, $binary);
            $imageSaved = true;
        }
    }

    if (!$imageSaved && isset($_FILES['image_file']) && is_uploaded_file($_FILES['image_file']['tmp_name'])) {
        $imageSaved = move_uploaded_file($_FILES['image_file']['tmp_name'], $inputImage);
        $source = 'upload';
    }

    if (!$imageSaved) {
        $pdo->prepare('DELETE FROM samples WHERE id = :id')->execute([':id' => $sampleId]);
        flash('error', 'No se recibio ninguna imagen para procesar.');
        redirect('/producer/show?id=' . $producerId);
    }

    $pdo->prepare(
        'UPDATE samples
         SET sample_code = :sample_code,
             detection_output_path = :detection_output_path,
             detection_source = :detection_source,
             updated_at = :updated_at
         WHERE id = :id'
    )->execute([
        ':sample_code' => $sampleCode,
        ':detection_output_path' => $outputJson,
        ':detection_source' => $source,
        ':updated_at' => $now,
        ':id' => $sampleId,
    ]);

    $result = PythonLauncher::runWebDetection(
        $sampleId,
        $sampleCode,
        $producer['name'],
        $inputImage,
        $outputJson,
        $outputImage,
        $source
    );

    if (!$result['ok'] && is_file($outputJson)) {
        $result['ok'] = true;
    }

    if (!$result['ok']) {
        $errorDetail = trim(($result['output'] ?: 'sin detalle'));
        if (!empty($result['python_path'])) {
            $errorDetail .= PHP_EOL . 'Python: ' . $result['python_path'];
        }
        $pdo->prepare(
            'UPDATE samples SET status = :status, notes = :notes, updated_at = :updated_at WHERE id = :id'
        )->execute([
            ':status' => 'error',
            ':notes' => trim(post_value('notes') . PHP_EOL . 'Error en deteccion: ' . $errorDetail),
            ':updated_at' => (new DateTimeImmutable())->format(DATE_ATOM),
            ':id' => $sampleId,
        ]);
        flash('error', 'No se pudo procesar la muestra en Python. ' . $errorDetail);
        redirect('/producer/show?id=' . $producerId);
    }

    $decoded = json_decode((string) file_get_contents($outputJson), true);
    if (!is_array($decoded) || !($decoded['result_saved'] ?? false)) {
        flash('error', 'Python termino pero no devolvio un resultado valido.');
        redirect('/producer/show?id=' . $producerId);
    }

    $counts = $decoded['counts'] ?? [];
    $confidence = isset($decoded['average_confidence']) ? ((float) $decoded['average_confidence']) * 100 : null;
    $capturedAt = (string) ($decoded['captured_at'] ?? $now);
    $preview = (string) ($decoded['preview_image'] ?? '');
    $notes = trim(post_value('notes'));
    $notes .= ($notes !== '' ? PHP_EOL : '') . 'Muestra procesada automaticamente desde la web.';

    $pdo->prepare(
        'UPDATE samples
         SET taken_at = :taken_at,
             status = :status,
             sano_count = :sano_count,
             broca_count = :broca_count,
             coco_count = :coco_count,
             confidence_avg = :confidence_avg,
             preview_image_path = :preview_image_path,
             notes = :notes,
             completed_at = :completed_at,
             updated_at = :updated_at
         WHERE id = :id'
    )->execute([
        ':taken_at' => $capturedAt,
        ':status' => 'procesada',
        ':sano_count' => max(0, (int) ($counts['sano'] ?? 0)),
        ':broca_count' => max(0, (int) ($counts['con_broca'] ?? 0)),
        ':coco_count' => max(0, (int) ($counts['coco'] ?? 0)),
        ':confidence_avg' => $confidence,
        ':preview_image_path' => $preview !== '' ? $preview : null,
        ':notes' => $notes,
        ':completed_at' => (new DateTimeImmutable())->format(DATE_ATOM),
        ':updated_at' => (new DateTimeImmutable())->format(DATE_ATOM),
        ':id' => $sampleId,
    ]);

    flash('success', 'Muestra procesada y guardada correctamente desde la web.');
    redirect('/producer/show?id=' . $producerId);
}

http_response_code(404);
View::render('No encontrado', static function (): void {
    ?>
    <section class="card">
        <h2 class="section-title">Pagina no encontrada</h2>
        <p class="muted">La ruta solicitada no existe.</p>
        <a class="btn btn-primary" href="/">Volver al inicio</a>
    </section>
    <?php
});
