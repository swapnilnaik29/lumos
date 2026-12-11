import 'dart:math';
import 'package:flutter/material.dart';

import '../theme/lumos_theme.dart';

class ThemeBackdrop extends StatefulWidget {
  final String themeName;
  final Widget child;

  const ThemeBackdrop({
    super.key,
    required this.themeName,
    required this.child,
  });

  @override
  State<ThemeBackdrop> createState() => _ThemeBackdropState();
}

class _ThemeBackdropState extends State<ThemeBackdrop>
    with SingleTickerProviderStateMixin {
  late final AnimationController _ctrl;
  late final List<_Flake> _flakes;

  @override
  void initState() {
    super.initState();
    final rng = Random(42);
    _flakes = List.generate(
      42,
      (_) => _Flake(
        x: rng.nextDouble(),
        y: rng.nextDouble(),
        radius: 1.8 + rng.nextDouble() * 3.0,
        speed: 0.08 + rng.nextDouble() * 0.14,
        phase: rng.nextDouble() * pi * 2,
      ),
    );
    _ctrl = AnimationController(
      vsync: this,
      duration: const Duration(seconds: 12),
    )..repeat();
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final p = LumosTheme.palettes[widget.themeName] ?? LumosTheme.palettes['pastel']!;
    final animated = widget.themeName != 'pastel';
    return Container(
      color: p.bg,
      child: Stack(
        children: [
          if (animated)
            Positioned.fill(
              child: IgnorePointer(
                child: AnimatedBuilder(
                  animation: _ctrl,
                  builder: (context, _) => CustomPaint(
                    painter: _BackdropPainter(
                      themeName: widget.themeName,
                      palette: p,
                      flakes: _flakes,
                      progress: _ctrl.value,
                    ),
                  ),
                ),
              ),
            ),
          Positioned.fill(child: widget.child),
        ],
      ),
    );
  }
}

class _Flake {
  final double x;
  final double y;
  final double radius;
  final double speed;
  final double phase;

  _Flake({
    required this.x,
    required this.y,
    required this.radius,
    required this.speed,
    required this.phase,
  });
}

class _BackdropPainter extends CustomPainter {
  final String themeName;
  final LumosPalette palette;
  final List<_Flake> flakes;
  final double progress;

  _BackdropPainter({
    required this.themeName,
    required this.palette,
    required this.flakes,
    required this.progress,
  });

  @override
  void paint(Canvas canvas, Size size) {
    if (themeName == 'winter') {
      final paint = Paint()..color = Colors.white.withValues(alpha: 0.85);
      for (final f in flakes) {
        final dy = ((f.y + progress * f.speed * 6.0) % 1.0) * size.height;
        final dx = (f.x * size.width) + sin(progress * pi * 4 + f.phase) * 14.0;
        canvas.drawCircle(Offset(dx, dy), f.radius, paint);
      }
    } else if (themeName == 'sunset') {
      final sunY = size.height * 0.14 + sin(progress * pi * 2) * 8.0;
      final sunX = size.width * 0.80;
      canvas.drawCircle(
        Offset(sunX, sunY),
        68,
        Paint()..color = const Color(0xFFFFC48C).withValues(alpha: 0.28),
      );
      canvas.drawCircle(
        Offset(sunX, sunY),
        42,
        Paint()..color = const Color(0xFFFFB278).withValues(alpha: 0.42),
      );
      final cloudPaint = Paint()..color = const Color(0xFFFFFAF6).withValues(alpha: 0.72);
      for (var i = 0; i < 6; i++) {
        final cx = ((progress * (0.9 + i * 0.18) + i * 0.22) % 1.3 - 0.15) * size.width;
        final cy = size.height * (0.10 + i * 0.13);
        canvas.drawCircle(Offset(cx - 18, cy + 4), 16, cloudPaint);
        canvas.drawCircle(Offset(cx, cy - 2), 22, cloudPaint);
        canvas.drawCircle(Offset(cx + 18, cy + 4), 15, cloudPaint);
      }
    } else if (themeName == 'forest') {
      // Larger darker-shade pine trees along the bottom
      final treePositions = [0.07, 0.22, 0.39, 0.63, 0.80, 0.94];
      final treeHeights = [235.0, 185.0, 215.0, 195.0, 250.0, 190.0];
      final lightTree = Paint()..color = const Color(0xFFA4C6B0);
      final darkTree = Paint()..color = const Color(0xFF84AE94);
      for (var i = 0; i < treePositions.length; i++) {
        final tx = size.width * treePositions[i];
        final th = treeHeights[i];
        final sway = sin(progress * pi * 4 + i) * 4.0;
        final p1 = Path()
          ..moveTo(tx + sway, size.height - th)
          ..lineTo(tx - 58, size.height)
          ..lineTo(tx + 58, size.height)
          ..close();
        canvas.drawPath(p1, lightTree);
        final p2 = Path()
          ..moveTo(tx + sway, size.height - th + 34)
          ..lineTo(tx - 44, size.height)
          ..lineTo(tx + 44, size.height)
          ..close();
        canvas.drawPath(p2, darkTree);
      }
      // Animated wind streaks
      final windPaint = Paint()
        ..color = const Color(0xFFBAD6C2)
        ..strokeWidth = 2.0
        ..strokeCap = StrokeCap.round;
      for (var i = 0; i < 4; i++) {
        final wx = ((progress * (1.8 + i * 0.35) + i * 0.28) % 1.3 - 0.15) * size.width;
        final wy = size.height * (0.18 + i * 0.17);
        canvas.drawLine(Offset(wx, wy), Offset(wx + 64, wy), windPaint);
      }
      // Animated gliding birds (6)
      final birdPaint = Paint()
        ..color = palette.muted.withValues(alpha: 0.9)
        ..strokeWidth = 2.0
        ..style = PaintingStyle.stroke
        ..strokeCap = StrokeCap.round;
      for (var i = 0; i < 6; i++) {
        final bx = ((progress * (1.1 + i * 0.22) + i * 0.24) % 1.25 - 0.12) * size.width;
        final by = size.height * (0.10 + i * 0.065);
        final flap = sin(progress * pi * 16 + i * 1.1) * 4.0;
        final bird = Path()
          ..moveTo(bx - 8, by + flap)
          ..lineTo(bx, by)
          ..lineTo(bx + 8, by + flap);
        canvas.drawPath(bird, birdPaint);
      }
    } else if (themeName == 'hogwarts') {
      // Floating golden Lumos candlelights & twinkling stars
      final haloPaint = Paint()..color = const Color(0xFFFACC64).withValues(alpha: 0.26);
      final corePaint = Paint()..color = const Color(0xFFFFEB9E).withValues(alpha: 0.72);
      for (var i = 0; i < 10; i++) {
        final fx = ((i * 0.11 + sin(progress * pi * 4 + i) * 0.03) % 1.0) * size.width;
        final fy = (1.0 - ((progress * (0.8 + (i % 3) * 0.25) + i * 0.13) % 1.1)) * size.height;
        canvas.drawCircle(Offset(fx, fy), 13, haloPaint);
        canvas.drawCircle(Offset(fx, fy), 4.5, corePaint);
      }
      final starPaint = Paint()
        ..color = const Color(0xFFDAB056).withValues(alpha: 0.65)
        ..strokeWidth = 1.5;
      for (var i = 0; i < 6; i++) {
        final sx = size.width * (0.12 + i * 0.15);
        final sy = size.height * (0.14 + (i % 3) * 0.22);
        final arm = 4.0 + sin(progress * pi * 8 + i).abs() * 4.0;
        canvas.drawLine(Offset(sx - arm, sy), Offset(sx + arm, sy), starPaint);
        canvas.drawLine(Offset(sx, sy - arm), Offset(sx, sy + arm), starPaint);
      }
    } else if (themeName == 'racetrack') {
      // Subtle oval track + small drifting pastel cars
      final trackRect = Rect.fromLTWH(28, 90, size.width - 56, size.height - 180);
      canvas.drawOval(
        trackRect,
        Paint()
          ..color = const Color(0xFFDADEE6)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 20,
      );
      canvas.drawOval(
        trackRect,
        Paint()
          ..color = const Color(0xFFF5F6F8)
          ..style = PaintingStyle.stroke
          ..strokeWidth = 2,
      );
      final carColors = [const Color(0xFFEB9191), const Color(0xFF8CB9F0)];
      for (var i = 0; i < 2; i++) {
        final ang = progress * pi * 4 + i * pi;
        final rx = trackRect.width * 0.5;
        final ry = trackRect.height * 0.5;
        final cx = trackRect.center.dx + cos(ang) * rx;
        final cy = trackRect.center.dy + sin(ang) * ry;
        final px = trackRect.center.dx + cos(ang - 0.14) * rx;
        final py = trackRect.center.dy + sin(ang - 0.14) * ry;
        canvas.drawCircle(Offset(px, py), 5, Paint()..color = const Color(0xFFE0E3E9));
        canvas.save();
        canvas.translate(cx, cy);
        canvas.rotate(ang + pi / 2 - 0.25);
        canvas.drawRRect(
          RRect.fromRectAndRadius(const Rect.fromLTWH(-10, -5, 20, 10), const Radius.circular(3)),
          Paint()..color = carColors[i],
        );
        canvas.restore();
      }
    }
  }

  @override
  bool shouldRepaint(covariant _BackdropPainter oldDelegate) => true;
}
