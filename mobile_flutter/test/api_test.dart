import 'dart:convert';
import 'dart:typed_data';

import 'package:faceattend_app/api.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

http.Response jsonRes(Object body, [int status = 200]) => http.Response.bytes(
    utf8.encode(jsonEncode(body)), status,
    headers: {'content-type': 'application/json; charset=utf-8'});

void main() {
  test('employeeByCode gọi đúng URL và giải mã tiếng Việt', () async {
    late Uri seen;
    final api = ApiClient('http://s:8000', client: MockClient((req) async {
      seen = req.url;
      return jsonRes({'id': 1, 'code': 'NV001', 'name': 'Nguyễn Văn An'});
    }));
    final e = await api.employeeByCode('NV001');
    expect(seen.toString(), 'http://s:8000/api/employees/by-code/NV001');
    expect(e['name'], 'Nguyễn Văn An');
  });

  test('lỗi 404 thành ApiException có thông điệp server', () async {
    final api = ApiClient('http://s:8000',
        client: MockClient((_) async => jsonRes({'detail': 'Không tìm thấy nhân viên'}, 404)));
    expect(() => api.employeeByCode('X'),
        throwsA(isA<ApiException>().having((e) => e.message, 'message', 'Không tìm thấy nhân viên')));
  });

  test('mất kết nối thành status 0', () async {
    final api = ApiClient('http://s:8000', client: MockClient((_) async => throw Exception('down')));
    expect(() => api.health(), throwsA(isA<ApiException>().having((e) => e.status, 'status', 0)));
  });

  test('attendance gửi tham số lọc', () async {
    late Uri seen;
    final api = ApiClient('http://s:8000', client: MockClient((req) async {
      seen = req.url;
      return jsonRes([
        {'day': '2026-12-14', 'kind': 'IN'}
      ]);
    }));
    final r = await api.attendance(3, '2026-12-01');
    expect(seen.queryParameters, {'employee_id': '3', 'day_from': '2026-12-01', 'limit': '500'});
    expect(r.length, 1);
  });

  test('monthlyFor lọc đúng nhân viên', () async {
    final api = ApiClient('http://s:8000', client: MockClient((_) async => jsonRes([
          {'employee_id': 1, 'days_present': 5},
          {'employee_id': 2, 'days_present': 7}
        ])));
    expect((await api.monthlyFor(2, '2026-12'))!['days_present'], 7);
    expect(await api.monthlyFor(9, '2026-12'), isNull);
  });

  test('recognize gửi multipart có ảnh', () async {
    String? ctype;
    List<int> body = [];
    final api = ApiClient('http://s:8000', client: MockClient((req) async {
      ctype = req.headers['content-type'];
      body = req.bodyBytes;
      expect(req.url.queryParameters['device_id'], 'android-app');
      return jsonRes({'recognized': true});
    }));
    final r = await api.recognize(Uint8List.fromList([0xff, 0xd8, 1, 2]));
    expect(r['recognized'], isTrue);
    expect(ctype, startsWith('multipart/form-data'));
    expect(latin1.decode(body), contains('name="image"'));
  });
}
