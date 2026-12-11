import 'package:flutter/material.dart';

class LumosPalette {
  final String key;
  final String label;
  final Color bg;
  final Color navy;
  final Color muted;
  final Color white;
  final Color lavender;
  final Color lavenderSoft;
  final Color coral;
  final Color coralSoft;
  final Color sky;
  final Color skySoft;
  final Color mint;
  final Color mintSoft;
  final Color peach;
  final Color peachSoft;
  final Color yellow;
  final Color yellowSoft;

  const LumosPalette({
    required this.key,
    required this.label,
    required this.bg,
    required this.navy,
    required this.muted,
    required this.white,
    required this.lavender,
    required this.lavenderSoft,
    required this.coral,
    required this.coralSoft,
    required this.sky,
    required this.skySoft,
    required this.mint,
    required this.mintSoft,
    required this.peach,
    required this.peachSoft,
    required this.yellow,
    required this.yellowSoft,
  });
}

class LumosTheme {
  static const Map<String, LumosPalette> palettes = {
    'pastel': LumosPalette(
      key: 'pastel',
      label: 'Pastel',
      bg: Color(0xFFF7F5F0),
      navy: Color(0xFF20283F),
      muted: Color(0xFF6C768C),
      white: Color(0xFFFFFFFF),
      lavender: Color(0xFFB9ACFF),
      lavenderSoft: Color(0xFFEFEBFF),
      coral: Color(0xFFFF9C91),
      coralSoft: Color(0xFFFFECEA),
      sky: Color(0xFF8CCBFA),
      skySoft: Color(0xFFE7F4FE),
      mint: Color(0xFFA6E5C4),
      mintSoft: Color(0xFFE8F8EF),
      peach: Color(0xFFFFE0CB),
      peachSoft: Color(0xFFFFF3EA),
      yellow: Color(0xFFFFE9A8),
      yellowSoft: Color(0xFFFFF8E3),
    ),
    'winter': LumosPalette(
      key: 'winter',
      label: 'Winter',
      bg: Color(0xFFE8F3FC),
      navy: Color(0xFF152944),
      muted: Color(0xFF58718E),
      white: Color(0xFFFCFEFF),
      lavender: Color(0xFF9EB4F7),
      lavenderSoft: Color(0xFFE5E9FF),
      coral: Color(0xFF7DB9E8),
      coralSoft: Color(0xFFDCECFC),
      sky: Color(0xFF6EB9F5),
      skySoft: Color(0xFFD6ECFD),
      mint: Color(0xFF94E0DE),
      mintSoft: Color(0xFFDCF7F5),
      peach: Color(0xFFD7E6F5),
      peachSoft: Color(0xFFEBF2FA),
      yellow: Color(0xFFC2DDFC),
      yellowSoft: Color(0xFFE1F0FF),
    ),
    'sunset': LumosPalette(
      key: 'sunset',
      label: 'Sunset',
      bg: Color(0xFFFDF2EC),
      navy: Color(0xFF2D1B2E),
      muted: Color(0xFF846072),
      white: Color(0xFFFFFBF8),
      lavender: Color(0xFFE5A4C4),
      lavenderSoft: Color(0xFFF9E2EC),
      coral: Color(0xFFFF8A73),
      coralSoft: Color(0xFFFFDFD6),
      sky: Color(0xFFFFB880),
      skySoft: Color(0xFFFFECD6),
      mint: Color(0xFFF4C29F),
      mintSoft: Color(0xFFFFF0DE),
      peach: Color(0xFFFFCDB8),
      peachSoft: Color(0xFFFFE5D9),
      yellow: Color(0xFFFFDE8A),
      yellowSoft: Color(0xFFFFF1CC),
    ),
    'forest': LumosPalette(
      key: 'forest',
      label: 'Forest',
      bg: Color(0xFFEEF4EF),
      navy: Color(0xFF1B3026),
      muted: Color(0xFF5C7668),
      white: Color(0xFFFCFEFC),
      lavender: Color(0xFF9BBFB5),
      lavenderSoft: Color(0xFFE2EEEA),
      coral: Color(0xFFD99880),
      coralSoft: Color(0xFFF7E7DE),
      sky: Color(0xFF91C6B8),
      skySoft: Color(0xFFDEF2EB),
      mint: Color(0xFF9AD6AE),
      mintSoft: Color(0xFFDBF3E2),
      peach: Color(0xFFE5DFC5),
      peachSoft: Color(0xFFF3F0E2),
      yellow: Color(0xFFE2DC9E),
      yellowSoft: Color(0xFFF5F2D6),
    ),
    'racetrack': LumosPalette(
      key: 'racetrack',
      label: 'Race Track',
      bg: Color(0xFFECEEF2),
      navy: Color(0xFF1E2433),
      muted: Color(0xFF667085),
      white: Color(0xFFFFFFFF),
      lavender: Color(0xFFB5BDD4),
      lavenderSoft: Color(0xFFEAECEF),
      coral: Color(0xFFEB8282),
      coralSoft: Color(0xFFFDEAEA),
      sky: Color(0xFF8AB4EB),
      skySoft: Color(0xFFE6F0FA),
      mint: Color(0xFF8ED4B6),
      mintSoft: Color(0xFFE5F5EE),
      peach: Color(0xFFE8D8CC),
      peachSoft: Color(0xFFF5F0EB),
      yellow: Color(0xFFF5D89A),
      yellowSoft: Color(0xFFFFF5E0),
    ),
    'hogwarts': LumosPalette(
      key: 'hogwarts',
      label: 'Hogwarts',
      bg: Color(0xFFF4ECD8),
      navy: Color(0xFF2A1E2E),
      muted: Color(0xFF6E5D66),
      white: Color(0xFFFFFBF2),
      lavender: Color(0xFFCBB8DE),
      lavenderSoft: Color(0xFFEEE5F6),
      coral: Color(0xFFD6706C),
      coralSoft: Color(0xFFFBE4E2),
      sky: Color(0xFF82A8DA),
      skySoft: Color(0xFFE3ECFA),
      mint: Color(0xFF88BC9C),
      mintSoft: Color(0xFFE1EFE6),
      peach: Color(0xFFEDD6B8),
      peachSoft: Color(0xFFFAEEEC),
      yellow: Color(0xFFF2D27A),
      yellowSoft: Color(0xFFFDF2D0),
    ),
  };

  static LumosPalette _active = palettes['pastel']!;

  static void setActive(String? key) {
    _active = palettes[(key ?? 'pastel').toLowerCase()] ?? palettes['pastel']!;
  }

  static LumosPalette get current => _active;

  static Color get bg => _active.bg;
  static Color get navy => _active.navy;
  static Color get muted => _active.muted;
  static Color get white => _active.white;
  static Color get lavender => _active.lavender;
  static Color get lavenderSoft => _active.lavenderSoft;
  static Color get coral => _active.coral;
  static Color get coralSoft => _active.coralSoft;
  static Color get sky => _active.sky;
  static Color get skySoft => _active.skySoft;
  static Color get mint => _active.mint;
  static Color get mintSoft => _active.mintSoft;
  static Color get peach => _active.peach;
  static Color get peachSoft => _active.peachSoft;
  static Color get yellow => _active.yellow;
  static Color get yellowSoft => _active.yellowSoft;

  static ThemeData build([String? themeKey]) {
    if (themeKey != null) setActive(themeKey);
    final p = _active;
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.light,
      scaffoldBackgroundColor: Colors.transparent,
      colorScheme: ColorScheme.fromSeed(
        seedColor: p.lavender,
        brightness: Brightness.light,
        surface: p.white,
        onSurface: p.navy,
      ),
      textTheme: TextTheme(
        displayLarge: TextStyle(color: p.navy, fontWeight: FontWeight.w800),
        headlineMedium: TextStyle(color: p.navy, fontWeight: FontWeight.w700),
        titleLarge: TextStyle(color: p.navy, fontWeight: FontWeight.w700),
        titleMedium: TextStyle(color: p.navy, fontWeight: FontWeight.w600),
        bodyLarge: TextStyle(color: p.navy),
        bodyMedium: TextStyle(color: p.navy),
        bodySmall: TextStyle(color: p.muted),
      ),
      appBarTheme: AppBarTheme(
        backgroundColor: Colors.transparent,
        foregroundColor: p.navy,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
      ),
      cardTheme: CardThemeData(
        color: p.white,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: p.white,
        elevation: 0,
        indicatorColor: p.lavenderSoft,
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => TextStyle(
            fontSize: 12,
            fontWeight: states.contains(WidgetState.selected)
                ? FontWeight.w700
                : FontWeight.w500,
            color: states.contains(WidgetState.selected) ? p.navy : p.muted,
          ),
        ),
        iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(
            color: states.contains(WidgetState.selected) ? p.navy : p.muted,
          ),
        ),
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        backgroundColor: p.navy,
        foregroundColor: p.white,
        elevation: 2,
      ),
    );
  }

  static BoxDecoration softCard({
    Color? color,
    double radius = 20,
  }) {
    final p = _active;
    return BoxDecoration(
      color: color ?? p.white,
      borderRadius: BorderRadius.circular(radius),
      boxShadow: [
        BoxShadow(
          color: p.navy.withValues(alpha: 0.05),
          blurRadius: 16,
          offset: const Offset(0, 6),
        ),
      ],
    );
  }
}
