# 设备租约生命周期

## 工具与运行环境

从[插件内的 `android-device-lock/` 目录](../SKILL.md#独立于项目执行)定位以下入口，在目标项目原工作目录调用。

- `scripts/adb-device-lock.sh` 支持 `acquire`、`renew` 和 `release`。无 Bash 时，通过 `node "$DEVICE_LOCK_PLUGIN_ROOT/../android-tools.mjs" android-device-lock` 追加相同子命令和参数。
- 运行租约控制器时，确保当前环境可直接执行 `adb`。面板参考中的 `adb` 查找规则仅适用于只读状态收集器。
- Git Bash 启动器保留设备端 Android 路径，Rust 控制器使用原生临时文件路径上传元数据。Windows 上带 shebang 的 adb 脚本由 Git Bash 按原参数执行，声明的解释器须在其环境中可用。

## 更新与验证

```bash
launcher="$DEVICE_LOCK_PLUGIN_ROOT/../android-tools.mjs"
node "$launcher" android-device-lock update
node "$launcher" android-device-lock --version
```

- `update` 获取[上游稳定版](https://github.com/storytellerF/android-device-lock/releases)。指定版本时用 `update --tag "$TAG"`。用户要求主分支构建时用 `update --main`，需要已登录的 GitHub CLI。尚无稳定版时，首次使用和默认更新会尝试下载最近成功的 `main` 推送产物。
- 核对更新输出的标签或提交及 SHA-256，再用 `--version` 确认程序能执行。`path` 可定位已校验的程序。正在运行的面板在重新连接 MCP 服务后使用新版。
- 支持 Linux、macOS、Windows 的 x64 和 ARM64。产物按平台缓存在用户目录，校验失败时不切换。若上游尚无可用构建、平台不支持或下载失败，报告具体原因，不在目标项目中临时实现工具。

## 参数与锁路径

- 每台设备的每次租约使用独立的私有令牌文件。获取、续租和释放可以跨会话调用，每次都用 `--serial` 指定同一设备，用 `--token-file` 指定同一令牌文件的绝对路径。`acquire` 独占创建令牌文件。路径已存在时拒绝获取，不覆盖原文件。不要预先创建空文件。
- 默认锁路径为 `/data/local/tmp/android-device-test.lock.d`。自定义时，各次调用的 `--lock-path` 和状态收集器的 `ANDROID_DEVICE_LOCK_PATH` 必须一致。路径须指向 `/data/local/tmp` 下的子目录，不含空路径段、`.` 或 `..`。切换路径前先结束已有测试。
- `--project-dir` 和 `--test-name` 仅标识项目和任务，不选择独立的锁。
- `acquire` 的 `--wait-timeout-seconds` 限制获取租约时的重试等待，默认 1800 秒，设为 0 只尝试一次。它不限制单次 adb 调用或设备端 `sync` 的耗时。

## 租期与续租

`acquire` 和 `renew` 都从本次操作的时间重新计算到期时间。`--max-timeout-seconds` 默认 1800 秒，最短 60 秒。低于下限时，控制器在连接设备前拒绝请求。续租时省略该参数可能缩短剩余租期。要保持指定的租期长度，每次都显式传入该值。控制器不会自动续租。

启动前估算任务总耗时，包括失败时收集日志、截图、停止进程和清理的时间。若任务可能超过租期，提前安排续租。

- 为同步、停止和清理预留时间，在租约到期前用下方示例中的变量执行 `"$lock" renew "${lease[@]}" --max-timeout-seconds 1800`。如果任务运行期间无法及时调用控制器，启动任务前先安排续租器，按剩余租期提前续租。
- 在发起续租前确定停止期限。为防止本次续租缩短租期，取原到期时间与「发起续租时刻加本次请求租期」中较早者。即使 adb 或 `sync` 仍在阻塞，也要能在该期限前停止设备工作，不能一直等待续租结果。
- 续租失败或归属不明时，不启动新工作，立即着手停止已有设备工作并确认停止。释放前先停止并等待续租器退出，避免争用 guard。

## 设备端同步

`acquire`、`renew` 和 `release` 默认在 guard 清理成功后执行一次设备端全局 `sync`，确认返回码为 0 后才报告成功。释放时在同步成功后删除已核对的本地令牌。等待占用、拒绝修改和 guard 清理失败都不会触发同步。同步可能等待同一设备上的其他写入，规划租期时要预留时间。

只有明确接受突然停机后目录状态可能回滚的风险时，才在该次命令后加 `--no-sync`，例如 `"$lock" renew "${lease[@]}" --max-timeout-seconds 1800 --no-sync`。该参数不影响后续调用，也不跳过归属检查和 guard 清理。

`acquire` 和 `renew` 在同步成功后、报告成功前检查本次发布的到期时间。显式跳过同步时也会检查。若已到期，命令返回非零并保留令牌，不自动重试或删除远端租约。此时其他调用方可能已接管，停止设备工作并[只读核查](#只读排查与恢复)。

同步失败时命令返回非零，保留令牌，已经完成的设备修改不会自动回滚。报告持久化未确认，不要据此强停模拟器。

- 获取后同步失败时，租约可能已生效。不要启动测试或覆盖令牌。核对归属后用原令牌释放。
- 续租后同步失败时，新到期时间可能已经生效。按[续租前确定的期限](#租期与续租)停止设备工作，再处理释放。
- 释放后同步失败时，核对设备和路径后用原参数重试 `release`。即使租约已不存在，默认仍会同步。此时无法核对本地文件归属，重试不会删除它，确认恢复后自行清理本次令牌。若出现其他持有者，不得修改其租约。

## 释放与关机

控制器删除租约并清理 guard 后，其他调用方就可以获取设备锁，包括在本次 `release` 等待 `sync` 时。释放成功只说明本次释放已完成，不能据此判断设备仍然空闲。关机前须等待释放命令成功退出，并确认有权独立控制实例启停且不会中断其他任务。共享设备上若无法排除新任务接入，保持设备运行。

## 获取和退出清理

以下 Bash 示例仅适用于在固定租期内完成、前台命令正常返回时所有设备工作都已停止的流程。将 `DEVICE_LOCK_PLUGIN_ROOT` 设为插件内的 `android-device-lock/` 目录的绝对路径，确认 `ANDROID_SERIAL` 指向测试实际使用的唯一设备。在项目外的私有系统临时目录下，为本次操作选一个尚不存在的子目录。将绝对路径设为 `LEASE_RECOVERY_DIR`，私下记录该路径和设备序列号，以便 Shell 中断后找回令牌文件。若命令会遗留进程，必须另行跟踪和确认其退出，不能根据根进程的退出码直接释放。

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

    status=0
    ./gradlew connectedAndroidTest || status=$?
    if (( status < 128 )); then stopped=true; fi
    exit "$status"
)
```

获取失败时立即退出，不启动测试。若 Shell 收到 INT 或 TERM 信号，或测试退出码大于等于 128，示例保留租约供人工恢复。普通程序也能返回这些退出码，不能据此断定进程收到信号。退出码小于 128 时，示例依照前述前提执行释放，即使测试失败也会清理。清理失败使原本成功的操作失败，保留已有非零状态。恢复前核对设备、进程和 guard，不能输出令牌内容。

## 只读排查与恢复

1. 核对设备序列号和锁路径，确认 adb 连接可用。检查本次测试进程、后台会话和续租器是否仍在运行。租约中的 PID 来自获取命令，命令退出不代表测试结束。Windows 的 Git Bash 强制终止原生程序 时也可能中断清理。
2. 查看[租约快照](device-leases.md)，再分别检查租约目录和同名 `.guard`。下面的 Bash 命令仅检查默认路径。使用自定义路径时按实际路径核查，避免把未经转义的值拼入远端脚本。命令失败或结果不完整时按未知状态处理。

```bash
MSYS_NO_PATHCONV=1 adb -s "${ANDROID_SERIAL:?}" shell '
    for path in /data/local/tmp/android-device-test.lock.d /data/local/tmp/android-device-test.lock.d.guard; do
        if [ -d "$path" ]; then echo "$path present"; else echo "$path directory not observed"; fi
    done'
```

3. 根据最后一次错误和只读结果决定下一步。由控制器校验租约元数据和归属，不用文本匹配提取令牌或到期时间，也不按目录修改时间推断过期。

| 观测结果 | 处理 |
| --- | --- |
| guard 存在 | 即使没有租约，也可能正在修改。保留 guard，联系设备管理者核对所有写入者。不能依据目录为空、存在时间或冷启动自动删除。 |
| 租约有效 | 等待持有方释放。仅当本次工作已停止、确认归属且 guard 已清理时，才可用原令牌重试释放。 |
| 元数据缺失、损坏、归属不符或 adb 失败 | 停止设备工作，保留现场。不推断租约过期，不直接删除目录。 |
| 获取时发布失败且远端回滚失败 | 保留本地令牌。设备上可能仅剩租约目录，先核对租约和 guard。元数据缺失时联系设备管理者核查，不能直接删除目录或覆盖令牌。 |
| 租约或 guard 删除失败 | 控制器保留本地令牌。租约可能已经删除，先核对两个目录，再决定是否重试。 |
| 仅本地令牌删除失败，或重复释放时没有租约 | 远端没有可核对的令牌。控制器不会在重试时删除未经验证的本地文件。核实设备、路径和归属后，仅清理本次操作留下的文件。 |

确认释放或确认未取得租约后，清理本次操作的临时文件、空目录和私有路径记录。
