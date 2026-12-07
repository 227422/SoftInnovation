package campus.app.core.network

import android.content.Context
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/**
 * 联调用的服务器地址覆盖项。
 *
 * 入口在启动页（登录页）。保存后重建界面即可生效，配置存在本应用私有目录，
 * 卸载即清除。要还原正式形态：删掉本文件，并把登录页上的「服务器地址」小节删掉。
 */
object ServerAddress {

    private const val PREFS = "campus.server"
    private const val KEY = "override"

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** 已保存的覆盖地址；为空表示用默认的本机地址。 */
    fun override(context: Context): String? =
        prefs(context).getString(KEY, null)?.trim()?.takeIf { it.isNotEmpty() }

    fun save(context: Context, value: String) {
        prefs(context).edit().putString(KEY, value.trim().trimEnd('/')).apply()
    }

    fun clear(context: Context) {
        prefs(context).edit().remove(KEY).apply()
    }

    /** 覆盖地址优先，其余候选地址保留作兜底（例如数据线联调仍可用）。 */
    fun candidates(context: Context, env: AppEnv): List<String> {
        val override = override(context) ?: return Env.baseUrlsOf(env)
        return listOf(override) + Env.baseUrlsOf(env).filter { it != override }
    }

    /**
     * 返回 null 表示可用，否则返回给用户看的错误原因。
     *
     * 远程地址必须是 https：应用的网络安全配置只对回环与模拟器网关照开明文，
     * 其他 http 地址会被系统直接拒绝，与其让人对着「网络错误」猜，不如在这里讲清楚。
     */
    fun validate(raw: String): String? {
        val value = raw.trim().trimEnd('/')
        if (value.isEmpty()) return "地址不能为空"
        val url = value.toHttpUrlOrNull() ?: return "地址格式不对，需要以 http:// 或 https:// 开头"
        val loopback = url.host in setOf("127.0.0.1", "localhost", "10.0.2.2")
        if (url.scheme != "https" && !loopback) {
            return "远程地址必须用 https://，只有本机和模拟器允许 http"
        }
        if (url.encodedPath != "/") return "只填到域名或端口即可，不要带路径"
        return null
    }
}
