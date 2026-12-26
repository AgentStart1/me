# 手动锁生命周期

优先用 [`run`](../SKILL.md#执行设备测试) 管理单条有界命令。设备操作跨越多个命令或需要续租时，从项目原目录使用 agent 管理的独立 Bash 会话，保持项目运行器和 CI 不变。按 skill 定位插件绝对路径，确认 `ANDROID_SERIAL` 是测试实际使用的唯一设备。所有操作沿用相同的序列号和锁路径。

## 长时间操作

在获取租约的同一子 Shell 内，启动设备工作前安排续租。始终使用获取时的设备、路径和令牌。

- 多个有界步骤可在步骤之间续租，预留停止和清理时间。下面的注释标明调用位置，续租失败不得启动下一步。
- 单条命令可能超过租期时，需要与命令生命周期一致的续租器，按剩余租期提前续租。续租失败或归属不明时，管理者必须在到期前停止设备工作并确认停止，不能只退出续租循环。释放前先停止并等待续租器退出，避免争用 guard。

## 获取和退出清理

以下示例仅适用于在固定租期内完成、前台命令正常返回时所有设备工作都已停止的流程。运行前在项目外的私有系统临时目录下，为本次操作选一个尚不存在的子目录。将绝对路径设为 `LEASE_RECOVERY_DIR`，在操作者私有记录中保存该路径和设备序列号，以便 Shell 中断后找回令牌文件。若命令会遗留进程，必须另行跟踪和确认其退出，不能根据根进程的退出码直接释放。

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

令牌不匹配时不得删除其他任务的锁。远程删除失败时保留令牌，按[恢复指引](../SKILL.md#取消清理与恢复)核对后重试。确认释放或确认未取得租约后，清理本次操作的临时文件、空目录和私有路径记录。

## 租约元数据

锁元数据至少包含 `project_dir`、`test_name`、`requested_at_utc`、`acquired_at_utc`、`max_timeout_seconds`、`expires_at_epoch`、`host`、`pid` 和 `owner_token`。随包工具还写入 `adb_serial` 和 `lock_path`。读取旧记录时允许缺少这两个字段，存在时必须是字符串。

租约元数据由 `scripts/lock-metadata.py` 使用 JSON 编码的占位值，从随包 `scripts/lock.json.template` 渲染。这两项资源必须与已安装辅助工具一同保留。字段提取和渲染都要严格校验 JSON，拒绝重复键和非有限值。
