import 'package:flutter/material.dart';

class LumosTheme {
  static const Color bg = Color(0xFFF7F5F0);            // #F7F5F0 Warm off-white
  static const Color navy = Color(0xFF20283F);          // #20283F Midnight navy
  static const Color muted = Color(0xFF6C768C);
  static const Color white = Color(0xFFFFFFFF);

  static const Color lavender = Color(0xFFB9ACFF);      // #B9ACFF
  static const Color lavenderSoft = Color(0xFFEFEBFF);
  static const Color coral = Color(0xFFFF9C91);         // #FF9C91
  static const Color coralSoft = Color(0xFFFFECEA);
  static const Color sky = Color(0xFF8CCBFA);           // #8CCBFA
  static const Color skySoft = Color(0xFFE7F4FE);
  static const Color mint = Color(0xFFA6E5C4);          // #A6E5C4
  static const Color mintSoft = Color(0xFFE8F8EF);
  static const Color peach = Color(0xFFFFE0CB);         // #FFE0CB
  static const Color peachSoft = Color(0xFFFFF3EA);
  static const Color yellow = Color(0xFFFFE9A8);        // #FFE9A8
  static const Color yellowSoft = Color(0xFFFFF8E3);

  static ThemeData build() {
    return ThemeData(
      useMaterial3: true,
      brightness: Brightness.light,
      scaffoldBackgroundColor: bg,
      colorScheme: ColorScheme.fromSeed(
        seedColor: lavender,
        brightness: Brightness.light,
        surface: white,
        onSurface: navy,
      ),
      textTheme: const TextTheme(
        displayLarge: TextStyle(color: navy, fontWeight: FontWeight.w800),
        headlineMedium: TextStyle(color: navy, fontWeight: FontWeight.w700),
        titleLarge: TextStyle(color: navy, fontWeight: FontWeight.w700),
        titleMedium: TextStyle(color: navy, fontWeight: FontWeight.w600),
        bodyLarge: TextStyle(color: navy),
        bodyMedium: TextStyle(color: navy),
        bodySmall: TextStyle(color: muted),
      ),
      appBarTheme: const AppBarTheme(
        backgroundColor: bg,
        foregroundColor: navy,
        elevation: 0,
        scrolledUnderElevation: 0,
        centerTitle: false,
      ),
      cardTheme: CardThemeData(
        color: white,
        elevation: 0,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(20),
        ),
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: white,
        elevation: 0,
        indicatorColor: lavenderSoft,
        labelTextStyle: WidgetStateProperty.resolveWith(
          (states) => TextStyle(
            fontSize: 12,
            fontWeight: states.contains(WidgetState.selected)
                ? FontWeight.w700
                : FontWeight.w500,
            color: states.contains(WidgetState.selected) ? navy : muted,
          ),
        ),
        iconTheme: WidgetStateProperty.resolveWith(
          (states) => IconThemeData(
            color: states.contains(WidgetState.selected) ? navy : muted,
          ),
        ),
      ),
      floatingActionButtonTheme: const FloatingActionButtonThemeData(
        backgroundColor: navy,
        foregroundColor: white,
        elevation: 2,
      ),
    );
  }

  static BoxDecoration softCard({
    Color color = white,
    double radius = 20,
  }) {
    return BoxDecoration(
      color: color,
      borderRadius: BorderRadius.circular(radius),
      boxShadow: [
        BoxShadow(
          color: navy.withValues(alpha: 0.05),
          blurRadius: 16,
          offset: const Offset(0, 6),
        ),
      ],
    );
  }
}
