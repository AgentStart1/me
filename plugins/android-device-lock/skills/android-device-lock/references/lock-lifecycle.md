# 设备租约生命周期

从目标项目原目录执行现有测试，保持项目运行器和 CI 不变。将 `DEVICE_LOCK_PLUGIN_ROOT` 设为[插件根目录](../SKILL.md#独立于项目执行)的绝对路径，确认 `ANDROID_SERIAL` 是测试实际使用的唯一设备。每台设备、每次租约使用独立的私有令牌文件。

控制器每次只执行一项操作。可以跨会话分别调用，无需让获取命令常驻。每次都传入相同的设备序列号、锁路径和 `--token-file` 绝对路径。不要复用仍在使用或尚待恢复的令牌文件。

| 操作 | 调用时机与结果 |
| --- | --- |
| `acquire` | 所有设备工作之前。成功退出后才可开始。等待上限由 `--wait-timeout-seconds` 指定，设为 0 只尝试一次。 |
| `renew` | 到期前延长租期。`--max-timeout-seconds` 从本次获取或续租计算，默认 1800 秒。控制器不会自动续租。 |
| `release` | 确认自有设备工作和续租器停止后执行。关机前等待命令退出并检查返回码，不能只看输出消息。 |

## 设备端同步

`acquire`、`renew` 和 `release` 默认在 guard 清理成功后执行一次设备端全局 `sync`，确认返回码为 0 后才报告成功。释放时在同步成功后删除已核对的本地令牌。等待占用、拒绝修改和 guard 清理失败都不会触发同步。同步可能等待同一设备上的其他写入，规划租期时要预留时间。

只有明确接受突然停机后目录状态可能回滚的风险时，才在该次命令后加 `--no-sync`，例如 `"$lock" renew "${lease[@]}" --no-sync`。该参数不影响后续调用，也不跳过归属检查和 guard 清理。

同步失败时命令返回非零，保留令牌，已经完成的设备修改不会自动回滚。报告持久化未确认，不要据此强停模拟器。

- 获取后同步失败时，租约可能已生效。不要启动测试或覆盖令牌。核对归属后用原令牌释放。
- 续租后同步失败时，停止后续操作，在原租期内停止设备工作并确认停止，再处理释放。
- 释放后同步失败时，核对设备和路径后用原参数重试 `release`。即使租约已不存在，默认仍会同步。此时无法核对本地文件归属，重试不会删除它，确认恢复后自行清理本次令牌。若出现其他持有者，不得修改其租约。

## 长时间操作

启动设备工作前安排续租，连同失败时收集日志、截图和停止进程的时间一起估算。

- 多个有界步骤可在步骤之间续租，预留停止和清理时间。下面的注释标明调用位置，续租失败不得启动下一步。
- 单条命令可能超过租期时，需要与命令生命周期一致的续租器，按剩余租期提前续租。续租失败或归属不明时，管理者必须在到期前停止设备工作并确认停止，不能只退出续租循环。释放前先停止并等待续租器退出，避免争用 guard。

## 获取和退出清理

以下 Bash 示例仅适用于在固定租期内完成、前台命令正常返回时所有设备工作都已停止的流程。运行前在项目外的私有系统临时目录下，为本次操作选一个尚不存在的子目录。将绝对路径设为 `LEASE_RECOVERY_DIR`，私下记录该路径和设备序列号，以便 Shell 中断后找回令牌文件。若命令会遗留进程，必须另行跟踪和确认其退出，不能根据根进程的退出码直接释放。

```bash
(
    lock="${DEVICE_LOCK_PLUGIN_ROOT:?}/scripts/adb-device-lock.sh"
    serial="${ANDROID_SERIAL:?}"
    recovery_dir="${LEASE_RECOVERY_DIR:?}"
    (umask 077 && mkdir -- "$recovery_dir") || exit 1
    token_file="$recovery_dir/owner.token"
    lease=(--serial "$serial" --token-file "$token_file")
    "$lock" acquire "${lease[@]}" --project-dir "$PWD" \
        --test-name "android-device-suite" --max-timeout-seconds 1800 || exit "$?"

    stopped=false
    finish_lease() {
        local status=$?
        if [[ $stopped != true ]] || ! "$lock" release "${lease[@]}"; then
            printf 'Check device work and lease ownership before recovery.\n' >&2
            if (( status == 0 )); then status=1; fi
        fi
        exit "$status"
    }
    trap finish_lease EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM

    # 多步操作需要续租时，在已完成的步骤与下一步之间、到期前执行下行。
    # "$lock" renew "${lease[@]}" --max-timeout-seconds 1800 || exit "$?"
    status=0
    ./gradlew connectedAndroidTest || status=$?
    if (( status < 128 )); then stopped=true; fi
    exit "$status"
)
```

获取失败时立即退出，不启动测试。示例将信号退出或无法确认停止的路径留给人工恢复。正常返回时，即使测试失败也进入释放流程。清理失败使原本成功的操作失败，保留已有非零状态。恢复前核对设备、进程和 guard，不能输出令牌内容。

## 只读排查与恢复

1. 核对设备序列号和锁路径，确认 adb 连接可用。检查本次测试进程、后台会话和续租器是否仍在运行。租约中的 PID 来自获取命令，命令退出不代表测试结束。Windows 的 Git Bash 强制终止原生 Python 时也可能中断清理。
2. 查看[租约快照](device-leases.md)，再分别检查租约目录和同名 `.guard`。下面的 Bash 命令仅检查默认路径。使用自定义路径时按实际路径核查，避免把未经转义的值拼入远端脚本。命令失败或结果不完整时按未知状态处理。

```bash
MSYS_NO_PATHCONV=1 adb -s "${ANDROID_SERIAL:?}" shell '
    for path in /data/local/tmp/android-device-test.lock.d /data/local/tmp/android-device-test.lock.d.guard; do
        if [ -d "$path" ]; then echo "$path present"; else echo "$path directory not observed"; fi
    done'
```

3. 根据最后一次错误和只读结果决定下一步。

| 观测结果 | 处理 |
| --- | --- |
| guard 存在 | 即使没有租约，也可能正在修改。保留 guard，联系设备管理者核对所有写入者。不能依据目录为空、存在时间或冷启动自动删除。 |
| 租约有效 | 等待持有方释放。仅当本次工作已停止、确认归属且 guard 已清理时，才可用原令牌重试释放。 |
| 元数据缺失、损坏、归属不符或 adb 失败 | 停止设备工作，保留现场。不推断租约过期，不直接删除目录。 |
| 租约或 guard 删除失败 | 控制器保留本地令牌。租约可能已经删除，先核对两个目录，再决定是否重试。 |
| 仅本地令牌删除失败，或重复释放时没有租约 | 远端没有可核对的令牌。控制器不会在重试时删除未经验证的本地文件。核实设备、路径和归属后，仅清理本次操作留下的文件。 |

确认释放或确认未取得租约后，清理本次操作的临时文件、空目录和私有路径记录。

## 租约元数据

锁元数据至少包含 `project_dir`、`test_name`、`requested_at_utc`、`acquired_at_utc`、`max_timeout_seconds`、`expires_at_epoch`、`host`、`pid` 和 `owner_token`。随包工具还写入 `adb_serial` 和 `lock_path`。读取旧记录时允许缺少这两个字段，存在时必须是字符串。

租约元数据由 `scripts/lock-metadata.py` 使用 JSON 编码的占位值，从随包 `scripts/lock.json.template` 渲染。这两项资源必须与已安装辅助工具一同保留。字段提取和渲染都要严格校验 JSON，拒绝重复键和非有限值。
