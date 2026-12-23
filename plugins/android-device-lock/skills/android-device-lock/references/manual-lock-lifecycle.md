# 手动锁生命周期

优先用 [`run`](../SKILL.md#执行设备测试) 管理单条有界命令。设备操作跨越多个命令或需要续租时，从项目原目录使用 agent 管理的独立 Bash 会话，保持项目运行器和 CI 不变。按 skill 定位插件绝对路径，确认 `ANDROID_SERIAL` 是测试实际使用的唯一设备。所有操作沿用相同的序列号和锁路径。

## 获取和退出清理

以下示例仅适用于在固定租期内完成、前台命令正常返回时所有设备工作都已停止的流程。运行前确认系统临时目录在项目外。若命令会遗留进程，必须另行跟踪和确认其退出，不能根据根进程的退出码直接释放。

```bash
(
    lock="${DEVICE_LOCK_PLUGIN_ROOT:?}/scripts/adb-device-lock.sh"
    serial="${ANDROID_SERIAL:?}"
    token_file="$(mktemp)" || exit 1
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

    status=0
    ./gradlew connectedAndroidTest || status=$?
    if (( status < 128 )); then stopped=true; fi
    exit "$status"
)
```

获取失败时立即退出，不启动测试。示例将信号退出或无法确认停止的路径留给人工恢复。正常返回时，即使测试失败也进入释放流程。清理失败使原本成功的操作失败，保留已有非零状态。恢复前核对设备、进程和 guard，令牌文件的位置仅在操作者环境中记录，不能输出令牌内容。

## 长时间操作

固定租期不足时，在同一会话中取得租约后安排续租，在到期前执行以下命令。示例中的变量沿用上方会话，不能等测试退出或释放后再执行。

```bash
"$lock" renew "${lease[@]}" --max-timeout-seconds 1800
```

按剩余租期定期续租。持续运行的命令需要与其生命周期一致的续租器。续租失败时，管理者必须在租约到期前停止设备工作并确认停止，只退出后台续租循环不够。停止续租器后再释放，避免两个操作争用 guard。

只使用获取时的令牌续租或释放。令牌不匹配时不删除其他任务的锁。远程删除失败时保留令牌，按[恢复指引](../SKILL.md#取消清理与恢复)核对后重试。确认释放后删除残留临时令牌文件。
