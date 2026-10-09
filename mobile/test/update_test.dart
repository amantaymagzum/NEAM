import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:neam/auth_session.dart';
import 'package:neam/main.dart';

class FakeApi extends Api {
  final calls = <Map<String, dynamic>>[];
  FakeApi() : super(AuthSession());
  @override
  Future<dynamic> call(String method, String path, [Json? body]) async {
    calls.add({'method': method, 'path': path, 'body': body});
    if (path == '/staff') {
      return [
        {'id': 'it1', 'name': 'Первый исполнитель'},
        {'id': 'it2', 'name': 'Второй исполнитель'},
      ];
    }
    return {'id': 1, 'number': 'NEAM-000001'};
  }
}

void main() {
  testWidgets('Department selection controls the yellow platform notice', (tester) async {
    final api = FakeApi();
    await tester.pumpWidget(MaterialApp(home: CreateScreen(api: api)));
    await tester.pumpAndSettle();
    expect(find.textContaining('ФИО, ИИН и должность'), findsOneWidget);
    await tester.tap(find.byType(DropdownButtonFormField<String>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Техперсонал').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('ФИО, ИИН и должность'), findsNothing);
    await tester.enterText(find.widgetWithText(TextFormField, 'Кабинет'), '204');
    await tester.enterText(find.widgetWithText(TextFormField, 'Описание проблемы'), 'Не работает освещение');
    await tester.ensureVisible(find.text('Отправить заявку'));
    await tester.tap(find.text('Отправить заявку'));
    await tester.pumpAndSettle();
    expect(api.calls.single['body']['department'], 'tech');
    expect(api.calls.single['body']['photos'], isEmpty);
    expect(tester.takeException(), isNull);
  });

  testWidgets('Transfer requires colleague and reason and sends both', (tester) async {
    final api = FakeApi();
    await tester.pumpWidget(MaterialApp(home: ChangeTicketScreen(
      api: api, ticket: {'id': 9, 'number': 'NEAM-000009'},
      user: {'id': 'it1', 'role': 'it'}, action: 'transfer')));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownButtonFormField<String>));
    await tester.pumpAndSettle();
    expect(find.text('Первый исполнитель'), findsNothing);
    await tester.tap(find.text('Второй исполнитель').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byType(TextFormField), 'Занят на другом объекте');
    await tester.ensureVisible(find.byType(FilledButton));
    await tester.tap(find.byType(FilledButton));
    await tester.pumpAndSettle();
    expect(api.calls.last['path'], '/tickets/9/transfer');
    expect(api.calls.last['body'], {'assignee_id': 'it2', 'reason': 'Занят на другом объекте'});
    expect(tester.takeException(), isNull);
  });

  testWidgets('Reopen preserves an explanatory reason in request', (tester) async {
    final api = FakeApi();
    await tester.pumpWidget(MaterialApp(home: ChangeTicketScreen(
      api: api, ticket: {'id': 9, 'number': 'NEAM-000009'},
      user: {'id': 'teacher', 'role': 'teacher'}, action: 'reopen')));
    await tester.pumpAndSettle();
    expect(find.byType(DropdownButtonFormField<String>), findsNothing);
    await tester.enterText(find.byType(TextFormField), 'Проблема повторилась');
    await tester.tap(find.byType(FilledButton));
    await tester.pumpAndSettle();
    expect(api.calls.single['path'], '/tickets/9/reopen');
    expect(api.calls.single['body'], {'reason': 'Проблема повторилась'});
  });
}
