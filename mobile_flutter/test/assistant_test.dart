import 'dart:convert';

import 'package:faceattend_app/api.dart';
import 'package:faceattend_app/logic.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

const draft = {
  'type': 'leave_draft',
  'leave_type': 'SICK',
  'leave_type_label': 'Ốm',
  'day_from': '2026-12-16',
  'day_to': '2026-12-16',
  'days': 1,
  'reason': 'Bị sốt',
  'letter': 'ĐƠN XIN NGHỈ PHÉP',
  'warnings': <String>[],
  'can_submit': true,
};

void main() {
  test('assistantChat gửi message + state và đọc JSON tiếng Việt', () async {
    late Map body;
    final api = ApiClient('http://s:8000', token: 'tok', client: MockClient((req) async {
      expect(req.url.path, '/api/assistant/chat');
      expect(req.headers['Authorization'], 'Bearer tok');
      body = jsonDecode(req.body) as Map;
      return http.Response.bytes(
          utf8.encode(jsonEncode({'intent': 'leave_draft', 'reply': 'Đã soạn đơn', 'cards': [draft], 'state': null})), 200,
          headers: {'content-type': 'application/json; charset=utf-8'});
    }));
    final res = await api.assistantChat('xin nghỉ ốm ngày mai', {'intent': 'leave_draft'});
    expect(body, {'message': 'xin nghỉ ốm ngày mai', 'state': {'intent': 'leave_draft'}});
    expect(res['reply'], 'Đã soạn đơn');
  });

  test('botMessage giữ thẻ, bỏ mục nội quy trùng với lời đáp', () {
    final m = botMessage({'intent': 'leave_draft', 'reply': 'x', 'cards': [draft]});
    expect(m.fromMe, isFalse);
    expect(m.cards.single['leave_type'], 'SICK');
    final p = botMessage({
      'intent': 'policy',
      'reply': 'Theo nội quy',
      'cards': [
        {'type': 'source', 'title': 'A', 'text': 'a'},
        {'type': 'source', 'title': 'B', 'text': 'b'},
      ],
    });
    expect(p.cards.map((c) => c['title']), ['B']);
    expect(botMessage({'reply': null}).text, '');
  });

  test('gợi ý và tham số gửi đơn từ thẻ nháp', () {
    expect(suggestionsOf({'suggestions': ['Còn bao nhiêu ngày phép?']}), ['Còn bao nhiêu ngày phép?']);
    expect(suggestionsOf({}), isEmpty);
    expect(leaveArgsFromCard(Map<String, dynamic>.from(draft)), ('SICK', '2026-12-16', '2026-12-16', 'Bị sốt'));
  });
}
