import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api.dart';
import 'screens/home_screen.dart';
import 'screens/setup_screen.dart';

const brand = Color(0xFF0F6E56);

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const FaceAttendApp());
}

class FaceAttendApp extends StatelessWidget {
  const FaceAttendApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'FaceAttend',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        colorScheme: ColorScheme.fromSeed(seedColor: brand, primary: brand),
        scaffoldBackgroundColor: const Color(0xFFF4F5F1),
        useMaterial3: true,
      ),
      home: const StartGate(),
    );
  }
}

/// Màn khởi động: đã lưu server + mã NV thì vào thẳng Trang chủ, chưa thì vào Cài đặt.
class StartGate extends StatefulWidget {
  const StartGate({super.key});

  @override
  State<StartGate> createState() => _StartGateState();
}

class _StartGateState extends State<StartGate> {
  @override
  void initState() {
    super.initState();
    _go();
  }

  Future<void> _go() async {
    final prefs = await SharedPreferences.getInstance();
    final server = prefs.getString('server');
    final code = prefs.getString('code');
    if (!mounted) return;
    if (server != null && code != null) {
      try {
        final api = ApiClient(server);
        final emp = await api.employeeByCode(code);
        if (!mounted) return;
        Navigator.of(context).pushReplacement(
            MaterialPageRoute(builder: (_) => HomeScreen(api: api, employee: emp)));
        return;
      } catch (_) {
        // server đổi IP hoặc tắt -> quay về màn cài đặt
      }
    }
    if (!mounted) return;
    Navigator.of(context).pushReplacement(
        MaterialPageRoute(builder: (_) => SetupScreen(initialServer: server, initialCode: code)));
  }

  @override
  Widget build(BuildContext context) =>
      const Scaffold(body: Center(child: CircularProgressIndicator()));
}
