import 'package:flutter_test/flutter_test.dart';
import 'package:neam/main.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';

void main() {
  testWidgets('Unauthenticated launch shows Microsoft login', (tester) async {
    FlutterSecureStorage.setMockInitialValues({});
    await tester.pumpWidget(const NeamApp());
    await tester.pumpAndSettle();
    expect(find.text('Войти через Microsoft'), findsOneWidget);
    expect(find.text('Очередь'), findsNothing);
    expect(find.text('Новая заявка'), findsNothing);
    expect(tester.takeException(), isNull);
  });
}
