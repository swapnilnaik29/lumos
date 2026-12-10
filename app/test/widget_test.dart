import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:app/main.dart';

void main() {
  testWidgets('LUMOS app shell renders 4 primary tabs', (WidgetTester tester) async {
    await tester.pumpWidget(
      const MaterialApp(home: LumosShell(autoConnect: false)),
    );
    expect(find.text('LUMOS'), findsOneWidget);
    expect(find.text('Home'), findsOneWidget);
    expect(find.text('Reminders'), findsOneWidget);
    expect(find.text('Tasks'), findsOneWidget);
    expect(find.text('Alarms'), findsOneWidget);
  });
}
