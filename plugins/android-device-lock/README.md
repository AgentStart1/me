# Android 设备锁

[Android 设备锁](skills/android-device-lock/SKILL.md)协调多个项目和测试框架对同一台真机或模拟器的访问。调用方负责管理测试进程，按[租约生命周期](skills/android-device-lock/references/lock-lifecycle.md)在测试前获取设备锁，按需续租，确认设备工作停止后释放。只需查看设备占用、任务和剩余租期时，使用 [Device Leases 面板](skills/android-device-lock/references/device-leases.md)。
