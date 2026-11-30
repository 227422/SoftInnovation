package campus.app.core.data

import android.content.Context
import campus.app.core.model.CityOption
import campus.app.core.model.ProvinceOption
import campus.app.core.network.JsonKit
import campus.app.core.network.array
import campus.app.core.network.str
import kotlinx.serialization.json.JsonObject

/**
 * 演示包专用：地域字典随包附带。
 *
 * 正式包从 `/v1/catalog/regions` 读取，本地不保留副本。
 */
object RegionCatalogLoader {

    private const val PATH = "catalog/regions.json"

    fun load(context: Context): List<ProvinceOption> {
        val text = context.assets.open(PATH).bufferedReader().use { it.readText() }
        val root = JsonKit.parseObject(text) ?: return emptyList()
        return root.array("items").mapNotNull { raw ->
            val province = raw as? JsonObject ?: return@mapNotNull null
            ProvinceOption(
                id = province.str("id") ?: return@mapNotNull null,
                name = province.str("name").orEmpty(),
                short = province.str("short") ?: province.str("name").orEmpty(),
                cities = province.array("cities").mapNotNull { item ->
                    val city = item as? JsonObject ?: return@mapNotNull null
                    CityOption(
                        id = city.str("id") ?: return@mapNotNull null,
                        name = city.str("name").orEmpty(),
                        short = city.str("short") ?: city.str("name").orEmpty(),
                    )
                },
            )
        }
    }
}
