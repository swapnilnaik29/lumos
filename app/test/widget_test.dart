import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:app/main.dart';

void main() {
  testWidgets('LUMOS app shell renders all navigation tabs', (WidgetTester tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: LumosShell(autoConnect: false)),
    );
    expect(find.text('LUMOS'), findsOneWidget);
    expect(find.byType(NavigationDestination), findsNWidgets(6));
    expect(find.byIcon(Icons.settings_outlined), findsOneWidget);
  });
}
