(function () {
    "use strict";

    var canvas = document.querySelector("[data-studio3d-canvas], #auth3d-canvas");
    if (!canvas || typeof THREE === "undefined") return;

    var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    var isAuthCanvas = canvas.id === "auth3d-canvas";
    var sceneBounds = canvas.parentElement;
    var bounds = canvas.closest(".auth-shell") || document.documentElement;
    function qualityPixelRatio() {
        var lowPower = window.innerWidth < 700
            || (navigator.hardwareConcurrency && navigator.hardwareConcurrency <= 4);
        return Math.min(window.devicePixelRatio || 1, lowPower ? 1 : 1.35);
    }

    var renderer;
    try {
        var webglContext = canvas.getContext("webgl2", { alpha: true, antialias: true })
            || canvas.getContext("webgl", { alpha: true, antialias: true });
        if (!webglContext) throw new Error("WebGL is unavailable");
        renderer = new THREE.WebGLRenderer({
            canvas: canvas,
            context: webglContext,
            antialias: true,
            alpha: true,
            powerPreference: "low-power"
        });
    } catch (error) {
        var context = canvas.getContext("2d");
        if (!context) {
            bounds.classList.add(isAuthCanvas ? "auth-shell-no-webgl" : "studio-no-webgl");
            return;
        }

        var width = 1;
        var height = 1;
        var fallbackTarget = { x: 0, y: 0 };
        var fallbackAngle = { x: 0, y: 0 };
        var fallbackVelocity = { x: 0, y: 0 };
        var fallbackTime = 0;
        var previousFrameTime = 0;

        function project(x, y, z) {
            var rotationX = fallbackAngle.x + Math.sin(fallbackTime * 0.36) * 0.03;
            var rotationY = fallbackAngle.y + Math.sin(fallbackTime * 0.5) * 0.08;
            var cos = Math.cos(rotationY);
            var sin = Math.sin(rotationY);
            var rotatedX = x * cos - z * sin;
            var rotatedZ = x * sin + z * cos;
            var scale = Math.min(width, height) * (width < 600 ? 0.075 : 0.1);
            return [
                width * ((width < 600 ? 0.5 : 0.53) + Math.sin(fallbackTime * 0.19) * 0.006)
                    + (rotatedX - rotatedZ) * scale * 0.72,
                height * (width < 600 ? 0.65 : 0.72) + (rotatedX + rotatedZ) * scale * 0.34
                    - (y + rotationX * x + Math.sin(fallbackTime * 0.72) * 0.05) * scale
            ];
        }

        function drawBox(box) {
            var x = box.x;
            var y = box.y;
            var z = box.z;
            var halfWidth = box.width / 2;
            var halfHeight = box.height / 2;
            var halfDepth = box.depth / 2;
            var rotation = box.rotation || 0;
            var cos = Math.cos(rotation);
            var sin = Math.sin(rotation);
            function point(dx, dy, dz) {
                return project(
                    x + dx * cos + dz * sin,
                    y + dy,
                    z - dx * sin + dz * cos
                );
            }
            var top = [
                point(-halfWidth, halfHeight, -halfDepth),
                point(halfWidth, halfHeight, -halfDepth),
                point(halfWidth, halfHeight, halfDepth),
                point(-halfWidth, halfHeight, halfDepth)
            ];
            var front = [
                point(-halfWidth, -halfHeight, halfDepth),
                point(halfWidth, -halfHeight, halfDepth),
                point(halfWidth, halfHeight, halfDepth),
                point(-halfWidth, halfHeight, halfDepth)
            ];
            var side = [
                point(halfWidth, -halfHeight, -halfDepth),
                point(halfWidth, -halfHeight, halfDepth),
                point(halfWidth, halfHeight, halfDepth),
                point(halfWidth, halfHeight, -halfDepth)
            ];

            [side, front, top].forEach(function (face, index) {
                context.beginPath();
                face.forEach(function (point, pointIndex) {
                    if (pointIndex === 0) context.moveTo(point[0], point[1]);
                    else context.lineTo(point[0], point[1]);
                });
                context.closePath();
                context.fillStyle = box.colors[index];
                context.fill();
                context.strokeStyle = box.edge || "rgba(177, 190, 205, 0.48)";
                context.lineWidth = 1;
                context.stroke();
            });
        }

        var fallbackOrbits = [
            { x: -1.05, y: -1.05, z: 0, rx: 3.5, ry: 1.55, rz: 1.4, tilt: 0.62, speed: 0.18, phase: 0, color: "rgba(115, 133, 153, 0.46)", width: 1.3 },
            { x: -1.05, y: -1.05, z: 0, rx: 3, ry: 1.85, rz: 1.6, tilt: 1.03, speed: -0.14, phase: 1.1, color: "rgba(79, 140, 255, 0.48)", width: 1.5 },
            { x: -1.05, y: -1.05, z: 0, rx: 3.8, ry: 1.2, rz: 1.9, tilt: 0.36, speed: 0.11, phase: 2.2, color: "rgba(123, 139, 158, 0.34)", width: 1 }
        ];
        var fallbackSatellites = [
            { orbit: 0, phase: 0.4, speed: 0.25, size: 0.28, accent: true },
            { orbit: 0, phase: 3.4, speed: 0.25, size: 0.2 },
            { orbit: 1, phase: 1.6, speed: -0.2, size: 0.24 },
            { orbit: 1, phase: 4.5, speed: -0.2, size: 0.18, accent: true },
            { orbit: 2, phase: 2.7, speed: 0.15, size: 0.22 }
        ];

        function orbitPoint(orbit, angle) {
            return {
                x: orbit.x + Math.cos(angle) * orbit.rx,
                y: orbit.y + Math.sin(angle) * orbit.ry * Math.sin(orbit.tilt),
                z: orbit.z + Math.sin(angle) * orbit.rz * Math.cos(orbit.tilt)
            };
        }

        function drawOrbit(orbit, front) {
            var drawing = false;
            context.beginPath();
            for (var index = 0; index <= 120; index++) {
                var angle = (index / 120) * Math.PI * 2 + fallbackTime * orbit.speed + orbit.phase;
                var point = orbitPoint(orbit, angle);
                if ((point.z >= orbit.z) !== front) {
                    drawing = false;
                    continue;
                }
                var projectedPoint = project(point.x, point.y, point.z);
                if (drawing) context.lineTo(projectedPoint[0], projectedPoint[1]);
                else context.moveTo(projectedPoint[0], projectedPoint[1]);
                drawing = true;
            }
            context.strokeStyle = orbit.color;
            context.lineWidth = orbit.width;
            context.stroke();
        }

        function drawFallback() {
            var pixelRatio = qualityPixelRatio();
            var rect = sceneBounds.getBoundingClientRect();
            width = Math.max(1, Math.floor(rect.width));
            height = Math.max(1, Math.floor(rect.height));
            var canvasWidth = Math.floor(width * pixelRatio);
            var canvasHeight = Math.floor(height * pixelRatio);
            if (canvas.width !== canvasWidth || canvas.height !== canvasHeight) {
                canvas.width = canvasWidth;
                canvas.height = canvasHeight;
            }
            context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);
            context.clearRect(0, 0, width, height);

            context.strokeStyle = document.documentElement.dataset.theme === "light"
                ? "rgba(65, 81, 98, 0.12)"
                : "rgba(132, 149, 169, 0.16)";
            context.lineWidth = 1;
            var gridOffset = (fallbackTime * 0.14) % 0.75;
            for (var grid = -9 - gridOffset; grid <= 9; grid += 0.75) {
                var startX = project(grid, -2.2, -9);
                var endX = project(grid, -2.2, 9);
                var startZ = project(-9, -2.2, grid);
                var endZ = project(9, -2.2, grid);
                context.beginPath();
                context.moveTo(startX[0], startX[1]);
                context.lineTo(endX[0], endX[1]);
                context.moveTo(startZ[0], startZ[1]);
                context.lineTo(endZ[0], endZ[1]);
                context.stroke();
            }

            for (var packetIndex = 0; packetIndex < 4; packetIndex++) {
                var packetProgress = (fallbackTime * 0.1 + packetIndex * 0.25) % 1;
                var packetX = -9 + packetProgress * 18;
                var packetZ = -2.1 - packetIndex * 0.18;
                var tail = project(packetX - 0.34, -2.12, packetZ);
                var packet = project(packetX, -2.12, packetZ);
                context.strokeStyle = document.documentElement.dataset.theme === "light"
                    ? "rgba(40, 104, 215, 0.18)"
                    : "rgba(79, 140, 255, 0.24)";
                context.beginPath();
                context.moveTo(tail[0], tail[1]);
                context.lineTo(packet[0], packet[1]);
                context.stroke();
                context.fillStyle = packetIndex === 0 ? "#4F8CFF" : "#6F8194";
                context.fillRect(packet[0] - 2, packet[1] - 2, 4, 4);
            }

            fallbackOrbits.forEach(function (orbit) {
                drawOrbit(orbit, false);
            });
            var modules = fallbackSatellites.map(function (satellite) {
                var orbit = fallbackOrbits[satellite.orbit];
                var point = orbitPoint(orbit, fallbackTime * satellite.speed + satellite.phase);
                return { satellite: satellite, point: point };
            });
            function drawModules(isFront) {
                modules.filter(function (module) {
                    return (module.point.z >= 0) === isFront;
                }).sort(function (a, b) {
                    return a.point.z - b.point.z;
                }).forEach(function (module) {
                    var size = module.satellite.size;
                    drawBox({
                        width: size, height: size, depth: size,
                        x: module.point.x, y: module.point.y, z: module.point.z,
                        rotation: fallbackTime * 0.35 + module.satellite.phase,
                        colors: module.satellite.accent
                            ? ["#26384F", "#31598A", "#4F8CFF"]
                            : ["#252F39", "#303B47", "#3B4B5B"],
                        edge: module.satellite.accent ? "#78A9FF" : "#8998A8"
                    });
                });
            }
            drawModules(false);

            drawBox({
                width: 1.55, height: 1.55, depth: 1.55, x: -1.05, y: -1.05, z: 0,
                rotation: fallbackTime * 0.12,
                colors: ["#222C37", "#303B47", "#43515F"], edge: "#91A0B1"
            });
            drawBox({
                width: 0.78, height: 0.78, depth: 0.78, x: -1.05, y: -1.05, z: 0.16,
                rotation: -fallbackTime * 0.28,
                colors: ["#26384F", "#31598A", "#4F8CFF"], edge: "#78A9FF"
            });
            drawBox({
                width: 0.42, height: 0.42, depth: 0.2, x: -1.05, y: -1.05, z: 0.68,
                rotation: fallbackTime * 0.18,
                colors: ["#31598A", "#4F8CFF", "#78A9FF"], edge: "#A8C8FF"
            });
            drawBox({
                width: 2.2, height: 2.2, depth: 2.2, x: -1.05, y: -1.05, z: 0,
                rotation: -fallbackTime * 0.16,
                colors: ["rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)", "rgba(0, 0, 0, 0)"],
                edge: "rgba(103, 135, 174, 0.7)"
            });

            fallbackOrbits.forEach(function (orbit) {
                drawOrbit(orbit, true);
            });
            drawModules(true);
        }

        function animateFallback(time) {
            if (document.hidden) {
                previousFrameTime = time;
                requestAnimationFrame(animateFallback);
                return;
            }

            var delta = previousFrameTime
                ? Math.min((time - previousFrameTime) / 1000, 0.04)
                : 0.016;
            previousFrameTime = time;
            fallbackTime += delta;
            var stiffness = 18;
            var damping = 7;
            var accelerationX = (fallbackTarget.y * -0.13 - fallbackAngle.x) * stiffness
                - fallbackVelocity.x * damping;
            var accelerationY = (fallbackTarget.x * 0.2 - fallbackAngle.y) * stiffness
                - fallbackVelocity.y * damping;
            fallbackVelocity.x += accelerationX * delta;
            fallbackVelocity.y += accelerationY * delta;
            fallbackAngle.x += fallbackVelocity.x * delta;
            fallbackAngle.y += fallbackVelocity.y * delta;
            drawFallback();
            requestAnimationFrame(animateFallback);
        }

        if (!reducedMotion) {
            window.addEventListener("pointermove", function (event) {
                fallbackTarget.x = (event.clientX / window.innerWidth) * 2 - 1;
                fallbackTarget.y = (event.clientY / window.innerHeight) * 2 - 1;
            }, { passive: true });

            window.addEventListener("pointerleave", function () {
                fallbackTarget.x = 0;
                fallbackTarget.y = 0;
            }, { passive: true });
        }

        window.addEventListener("resize", drawFallback, { passive: true });
        window.addEventListener("app-theme-change", drawFallback);
        drawFallback();
        if (!reducedMotion) requestAnimationFrame(animateFallback);
        return;
    }
    renderer.setPixelRatio(qualityPixelRatio());

    var scene = new THREE.Scene();
    var camera = new THREE.PerspectiveCamera(36, 1, 0.1, 100);
    camera.position.set(5.2, 3.4, 7.4);
    camera.lookAt(0, -0.45, 0);

    scene.add(new THREE.AmbientLight(0x9EABB9, 1.5));

    var keyLight = new THREE.DirectionalLight(0xE2E8F0, 2.1);
    keyLight.position.set(-3, 6, 5);
    scene.add(keyLight);

    var edgeLight = new THREE.DirectionalLight(0x4F8CFF, 1.15);
    edgeLight.position.set(5, 2, -4);
    scene.add(edgeLight);

    var assemblyBaseY = -1.05;
    var compactLayout = false;
    var assembly = new THREE.Group();
    assembly.rotation.set(-0.06, 0.22, 0);
    assembly.position.set(-1.05, assemblyBaseY, 0);
    assembly.scale.setScalar(0.78);
    scene.add(assembly);

    var materials = {
        body: new THREE.MeshStandardMaterial({ color: 0x252F3A, metalness: 0.52, roughness: 0.46 }),
        face: new THREE.MeshStandardMaterial({ color: 0x354352, metalness: 0.42, roughness: 0.4 }),
        accent: new THREE.MeshStandardMaterial({ color: 0x31598A, metalness: 0.58, roughness: 0.32 }),
        accentFace: new THREE.MeshStandardMaterial({ color: 0x4F8CFF, metalness: 0.5, roughness: 0.3 })
    };

    function addBlock(width, height, depth, x, y, z, material, edgeColor, edgeOpacity) {
        var geometry = new THREE.BoxGeometry(width, height, depth);
        var block = new THREE.Mesh(geometry, material);
        block.position.set(x, y, z);
        if (edgeColor) {
            var edges = new THREE.LineSegments(
                new THREE.EdgesGeometry(geometry),
                new THREE.LineBasicMaterial({
                    color: edgeColor,
                    transparent: true,
                    opacity: edgeOpacity || 0.5
                })
            );
            block.add(edges);
        }
        assembly.add(block);
        return block;
    }

    addBlock(1.55, 1.55, 1.55, 0, 0, 0, materials.body, 0x91A0B1, 0.58);
    addBlock(0.78, 0.78, 0.78, 0, 0, 0.16, materials.face, 0x91A0B1, 0.62);
    addBlock(0.42, 0.42, 0.2, 0, 0, 0.68, materials.accentFace, 0xA8C8FF, 0.82);

    function addWireCube(size, color, opacity) {
        var geometry = new THREE.BoxGeometry(size, size, size);
        var frame = new THREE.LineSegments(
            new THREE.EdgesGeometry(geometry),
            new THREE.LineBasicMaterial({ color: color, transparent: true, opacity: opacity })
        );
        assembly.add(frame);
        return frame;
    }

    var coreFrames = [
        { mesh: addWireCube(2.18, 0x718094, 0.56), rotation: [0.18, 0.1, 0.08], speed: 0.11 },
        { mesh: addWireCube(2.55, 0x4F8CFF, 0.48), rotation: [0.7, 0.45, -0.2], speed: -0.08 }
    ];
    coreFrames.forEach(function (frame) {
        frame.mesh.rotation.set(frame.rotation[0], frame.rotation[1], frame.rotation[2]);
    });

    var orbitRails = [
        { radius: 3.25, tube: 0.016, arc: 5.15, color: 0x74869A, rotation: [1.12, 0.18, 0.12], speed: 0.09 },
        { radius: 3.7, tube: 0.014, arc: 4.75, color: 0x4F8CFF, rotation: [0.48, 0.92, 0.42], speed: -0.07 },
        { radius: 2.9, tube: 0.012, arc: 5.35, color: 0x9AA8B7, rotation: [1.62, 0.28, 1.12], speed: 0.06 }
    ].map(function (item) {
        var rail = new THREE.Mesh(
            new THREE.TorusGeometry(item.radius, item.tube, 8, 96, item.arc),
            new THREE.MeshStandardMaterial({
                color: item.color,
                metalness: 0.58,
                roughness: 0.42,
                emissive: item.color,
                emissiveIntensity: item.color === 0x4F8CFF ? 0.08 : 0.025
            })
        );
        rail.rotation.set(item.rotation[0], item.rotation[1], item.rotation[2]);
        rail.scale.set(1, 0.72, 1);
        assembly.add(rail);
        item.mesh = rail;
        return item;
    });

    var satelliteSpecs = [
        { rx: 3.35, ry: 1.5, rz: 1.4, tilt: 0.62, phase: 0.4, speed: 0.24, size: 0.3, accent: true },
        { rx: 3.35, ry: 1.5, rz: 1.4, tilt: 0.62, phase: 3.45, speed: 0.24, size: 0.22 },
        { rx: 2.95, ry: 1.8, rz: 1.6, tilt: 1.03, phase: 1.6, speed: -0.2, size: 0.25 },
        { rx: 2.95, ry: 1.8, rz: 1.6, tilt: 1.03, phase: 4.5, speed: -0.2, size: 0.19, accent: true },
        { rx: 3.85, ry: 1.15, rz: 1.85, tilt: 0.36, phase: 2.7, speed: 0.15, size: 0.23 }
    ];
    var satellites = satelliteSpecs.map(function (item) {
        var group = new THREE.Group();
        var material = item.accent ? materials.accent : materials.face;
        var geometry = new THREE.BoxGeometry(item.size, item.size, item.size);
        var block = new THREE.Mesh(geometry, material);
        block.add(new THREE.LineSegments(
            new THREE.EdgesGeometry(geometry),
            new THREE.LineBasicMaterial({
                color: item.accent ? 0x8AB6FF : 0xA6B4C3,
                transparent: true,
                opacity: 0.68
            })
        ));
        group.add(block);
        if (item.accent) {
            var marker = new THREE.Mesh(
                new THREE.BoxGeometry(item.size * 0.34, item.size * 0.34, 0.025),
                materials.accentFace
            );
            marker.position.z = item.size * 0.52;
            group.add(marker);
        }
        assembly.add(group);
        item.mesh = group;
        return item;
    });

    var gridVertices = [];
    for (var line = -9; line <= 9; line += 1) {
        gridVertices.push(line, -2.2, -9, line, -2.2, 9);
        gridVertices.push(-9, -2.2, line, 9, -2.2, line);
    }
    var gridGeometry = new THREE.BufferGeometry();
    gridGeometry.setAttribute("position", new THREE.Float32BufferAttribute(gridVertices, 3));
    var blueprintGrid = new THREE.LineSegments(
        gridGeometry,
        new THREE.LineBasicMaterial({ color: 0x637181, transparent: true, opacity: 0.18 })
    );
    scene.add(blueprintGrid);

    var floaterGeometry = new THREE.BoxGeometry(0.16, 0.16, 0.16);
    var floaterMaterials = [
        new THREE.MeshBasicMaterial({ color: 0x718094, wireframe: true, transparent: true, opacity: 0.45 }),
        new THREE.MeshBasicMaterial({ color: 0x4F8CFF, wireframe: true, transparent: true, opacity: 0.58 })
    ];
    var floaters = [
        { x: -6.4, y: -1.55, z: -1.6, phase: 0.2, material: 0 },
        { x: 6.4, y: 1.35, z: -1.3, phase: 1.3, material: 1 },
        { x: 5.7, y: -1.1, z: -0.7, phase: 2.1, material: 0 },
        { x: -5.7, y: -0.9, z: -1.2, phase: 3.4, material: 0 },
        { x: 3.9, y: -2.25, z: -0.9, phase: 4.1, material: 1 }
    ].map(function (item) {
        var mesh = new THREE.Mesh(floaterGeometry, floaterMaterials[item.material]);
        mesh.position.set(item.x, item.y, item.z);
        scene.add(mesh);
        item.mesh = mesh;
        return item;
    });

    var dataCurve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(-8, -1.65, -1.5),
        new THREE.Vector3(-7.3, -0.8, -1.7),
        new THREE.Vector3(-5.4, -0.45, -2),
        new THREE.Vector3(-2.4, -0.7, -2.2),
        new THREE.Vector3(0.8, -1.15, -2.2),
        new THREE.Vector3(4.1, -1.45, -1.9),
        new THREE.Vector3(7.5, -0.85, -1.6),
        new THREE.Vector3(8, -1.8, -1.4),
        new THREE.Vector3(5.2, -2.65, -1.6),
        new THREE.Vector3(1.7, -2.9, -1.8),
        new THREE.Vector3(-2.4, -2.65, -1.8),
        new THREE.Vector3(-6, -2.2, -1.6),
        new THREE.Vector3(-8, -1.65, -1.5)
    ]);
    var dataLine = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints(dataCurve.getPoints(90)),
        new THREE.LineBasicMaterial({ color: 0x718094, transparent: true, opacity: 0.18 })
    );
    scene.add(dataLine);

    var dataPackets = [
        new THREE.MeshBasicMaterial({ color: 0x4F8CFF }),
        new THREE.MeshBasicMaterial({ color: 0x70B89A }),
        new THREE.MeshBasicMaterial({ color: 0xAAB7C5 })
    ].map(function (material) {
        var packet = new THREE.Mesh(new THREE.SphereGeometry(0.035, 8, 8), material);
        scene.add(packet);
        return packet;
    });
    dataPackets.forEach(function (packet, index) {
        packet.position.copy(dataCurve.getPointAt(index / dataPackets.length));
    });

    function resize() {
        var rect = sceneBounds.getBoundingClientRect();
        var width = Math.max(1, Math.floor(rect.width));
        var height = Math.max(1, Math.floor(rect.height));
        renderer.setPixelRatio(qualityPixelRatio());
        renderer.setSize(width, height, false);
        camera.aspect = width / height;
        compactLayout = width < 700;
        assembly.position.x = compactLayout ? -0.15 : -1.05;
        assemblyBaseY = compactLayout ? -0.85 : -1.05;
        assembly.position.y = assemblyBaseY;
        assembly.scale.setScalar(compactLayout ? 0.62 : 0.78);
        camera.updateProjectionMatrix();
        renderer.render(scene, camera);
    }

    var target = { x: 0, y: 0 };
    var velocity = { x: 0, y: 0 };
    var previousTime = 0;
    function animate(time) {
        if (document.hidden) {
            previousTime = time;
            requestAnimationFrame(animate);
            return;
        }

        if (!reducedMotion) {
            var delta = Math.min((time - previousTime) / 1000 || 0.016, 0.04);
            previousTime = time;
            var seconds = time / 1000;
            var stiffness = 26;
            var damping = 9;
            var desiredRotationX = -0.06 + target.y * -0.13 + Math.sin(seconds * 0.36) * 0.035;
            var desiredRotationY = 0.22 + target.x * 0.2 + Math.sin(seconds * 0.5) * 0.085;
            var accelerationX = (desiredRotationX - assembly.rotation.x) * stiffness - velocity.x * damping;
            var accelerationY = (desiredRotationY - assembly.rotation.y) * stiffness - velocity.y * damping;
            velocity.x += accelerationX * delta;
            velocity.y += accelerationY * delta;
            assembly.rotation.x += velocity.x * delta;
            assembly.rotation.y += velocity.y * delta;
            assembly.position.y = assemblyBaseY + Math.sin(seconds * 0.8) * 0.05;

            coreFrames.forEach(function (frame) {
                frame.mesh.rotation.y = frame.rotation[1] + seconds * frame.speed;
                frame.mesh.rotation.z = frame.rotation[2] + Math.sin(seconds * 0.3) * 0.08;
            });
            orbitRails.forEach(function (item) {
                item.mesh.rotation.x = item.rotation[0] + Math.sin(seconds * item.speed) * 0.08;
                item.mesh.rotation.y = item.rotation[1] + seconds * item.speed;
                item.mesh.rotation.z = item.rotation[2] + seconds * item.speed * 0.65;
            });
            satellites.forEach(function (item) {
                var angle = seconds * item.speed + item.phase;
                item.mesh.position.set(
                    Math.cos(angle) * item.rx,
                    Math.sin(angle) * item.ry * Math.sin(item.tilt),
                    Math.sin(angle) * item.rz * Math.cos(item.tilt)
                );
                item.mesh.rotation.set(
                    seconds * 0.28 + item.phase,
                    seconds * 0.4 + item.phase,
                    seconds * 0.2
                );
            });

            blueprintGrid.position.x = Math.sin(seconds * 0.13) * 0.05;
            blueprintGrid.position.z = (seconds * 0.08) % 0.4 - 0.2;
            floaters.forEach(function (item) {
                item.mesh.position.set(
                    item.x + Math.sin(seconds * 0.32 + item.phase) * 0.1,
                    item.y + Math.sin(seconds * 0.78 + item.phase) * 0.18,
                    item.z + Math.cos(seconds * 0.42 + item.phase) * 0.08
                );
                item.mesh.rotation.x = seconds * 0.3 + item.phase;
                item.mesh.rotation.y = seconds * 0.42 + item.phase;
            });
            dataPackets.forEach(function (packet, index) {
                packet.position.copy(dataCurve.getPointAt((seconds * 0.1 + index / dataPackets.length) % 1));
            });
            renderer.render(scene, camera);
        }
        requestAnimationFrame(animate);
    }

    window.addEventListener("pointermove", function (event) {
        target.x = (event.clientX / window.innerWidth) * 2 - 1;
        target.y = (event.clientY / window.innerHeight) * 2 - 1;
    }, { passive: true });

    window.addEventListener("pointerleave", function () {
        target.x = 0;
        target.y = 0;
    }, { passive: true });

    window.addEventListener("resize", resize, { passive: true });
    resize();
    if (!reducedMotion) requestAnimationFrame(animate);
})();
