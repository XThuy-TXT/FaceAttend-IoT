import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

class ApiException implements Exception {
  final int status;
  final String message;
  ApiException(this.status, this.message);
  @override
  String toString() => message;
}

/// Gọi REST API của server FaceAttend (cùng API với Web, Desktop, ESP32).
class ApiClient {
  final String base;
  final http.Client _http;
  final Duration timeout;

  ApiClient(this.base, {http.Client? client, this.timeout = const Duration(seconds: 10)})
      : _http = client ?? http.Client();

  Uri _u(String path, [Map<String, String>? q]) => Uri.parse('$base/api$path').replace(queryParameters: q);

  dynamic _decode(http.Response r) {
    final body = utf8.decode(r.bodyBytes);
    final data = body.isEmpty ? null : jsonDecode(body);
    if (r.statusCode >= 400) {
      final msg = (data is Map && data['detail'] != null) ? data['detail'].toString() : 'Lỗi ${r.statusCode}';
      throw ApiException(r.statusCode, msg);
    }
    return data;
  }

  Future<dynamic> _get(String path, [Map<String, String>? q]) async {
    try {
      return _decode(await _http.get(_u(path, q)).timeout(timeout));
    } on ApiException {
      rethrow;
    } catch (e) {
      throw ApiException(0, 'Không kết nối được server $base');
    }
  }

  Future<Map<String, dynamic>> health() async => (await _get('/health')) as Map<String, dynamic>;

  Future<Map<String, dynamic>> employeeByCode(String code) async =>
      (await _get('/employees/by-code/${Uri.encodeComponent(code)}')) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> attendance(int employeeId, String dayFrom) async {
    final list = await _get('/attendance', {'employee_id': '$employeeId', 'day_from': dayFrom, 'limit': '500'});
    return (list as List).cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>?> monthlyFor(int employeeId, String month) async {
    final list = (await _get('/reports/monthly', {'month': month})) as List;
    for (final r in list.cast<Map<String, dynamic>>()) {
      if (r['employee_id'] == employeeId) return r;
    }
    return null;
  }

  Future<Map<String, dynamic>> recognize(Uint8List jpeg, {String deviceId = 'android-app'}) async {
    final req = http.MultipartRequest('POST', _u('/recognize', {'device_id': deviceId}))
      ..files.add(http.MultipartFile.fromBytes('image', jpeg, filename: 'face.jpg'));
    try {
      final streamed = await _http.send(req).timeout(timeout);
      return _decode(await http.Response.fromStream(streamed)) as Map<String, dynamic>;
    } on ApiException {
      rethrow;
    } catch (e) {
      throw ApiException(0, 'Không kết nối được server $base');
    }
  }
}
