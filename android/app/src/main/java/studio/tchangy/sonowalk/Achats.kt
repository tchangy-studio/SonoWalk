package studio.tchangy.sonowalk

import android.app.Activity
import android.content.Context
import com.android.billingclient.api.AcknowledgePurchaseParams
import com.android.billingclient.api.BillingClient
import com.android.billingclient.api.BillingClientStateListener
import com.android.billingclient.api.BillingFlowParams
import com.android.billingclient.api.BillingResult
import com.android.billingclient.api.PendingPurchasesParams
import com.android.billingclient.api.ProductDetails
import com.android.billingclient.api.Purchase
import com.android.billingclient.api.QueryProductDetailsParams
import com.android.billingclient.api.QueryPurchasesParams
import com.android.billingclient.api.acknowledgePurchase
import com.android.billingclient.api.queryProductDetails
import com.android.billingclient.api.queryPurchasesAsync
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONArray
import org.json.JSONObject

/**
 * Boutique de skins : l'appli est gratuite, certains skins s'achètent une fois (achat intégré Google Play).
 * Le paiement se fait entièrement chez Google ; l'appli ne garde que la liste des skins possédés,
 * pour les afficher même sans réseau. Le catalogue est dans l'APK : web/boutique/catalogue.json.
 */
class Achats(private val context: Context) {
    private val prefs = context.getSharedPreferences("sonowalk-boutique", Context.MODE_PRIVATE)
    private var client: BillingClient? = null
    private var details = mapOf<String, ProductDetails>()
    private var attenteAchat: CompletableDeferred<Pair<BillingResult, List<Purchase>?>>? = null

    /** Skins possédés (identifiants de skin), gardés entre deux lancements. */
    val possedes: Set<String> get() = prefs.getStringSet("possedes", emptySet()) ?: emptySet()

    private val cat: List<JSONObject> by lazy {
        runCatching {
            val a = JSONArray(context.assets.open("web/boutique/catalogue.json").bufferedReader().readText())
            (0 until a.length()).map { a.getJSONObject(it) }
        }.getOrDefault(emptyList())
    }
    fun catalogue(): List<JSONObject> = cat
    fun commande(id: String): String = runCatching { JSONObject(prefs.getString("commandes", "{}") ?: "{}").optString(id) }.getOrDefault("")
    fun estEnVente(id: String) = cat.any { it.optString("id") == id }

    private suspend fun connecte(): BillingClient? {
        client?.takeIf { it.isReady }?.let { return it }
        val c = BillingClient.newBuilder(context)
            .setListener { r, achats -> attenteAchat?.complete(r to achats); attenteAchat = null }
            .enablePendingPurchases(PendingPurchasesParams.newBuilder().enableOneTimeProducts().build())
            .build()
        val pret = CompletableDeferred<Boolean>()
        c.startConnection(object : BillingClientStateListener {
            override fun onBillingSetupFinished(r: BillingResult) { pret.complete(r.responseCode == BillingClient.BillingResponseCode.OK) }
            override fun onBillingServiceDisconnected() { pret.complete(false) }
        })
        val ok = withTimeoutOrNull(8000) { pret.await() } ?: false
        if (!ok) { runCatching { c.endConnection() }; return null }
        client = c
        return c
    }

    private fun skinDe(produit: String) = catalogue().firstOrNull { it.optString("produit") == produit }?.optString("id")

    /** Met à jour la liste des skins possédés auprès de Google Play (et valide les achats pas encore confirmés). */
    private suspend fun rafraichir(c: BillingClient) {
        val r = c.queryPurchasesAsync(QueryPurchasesParams.newBuilder().setProductType(BillingClient.ProductType.INAPP).build())
        if (r.billingResult.responseCode != BillingClient.BillingResponseCode.OK) return
        val l = mutableSetOf<String>()
        val commandes = JSONObject()
        for (p in r.purchasesList) traiter(c, p)?.let { ids -> l += ids; ids.forEach { commandes.put(it, p.orderId ?: p.purchaseToken.take(24)) } }
        prefs.edit().putStringSet("possedes", l).putString("commandes", commandes.toString()).apply()
    }

    private suspend fun traiter(c: BillingClient, p: Purchase): Collection<String>? {
        if (p.purchaseState != Purchase.PurchaseState.PURCHASED) return null
        if (!p.isAcknowledged) c.acknowledgePurchase(AcknowledgePurchaseParams.newBuilder().setPurchaseToken(p.purchaseToken).build())
        return p.products.mapNotNull(::skinDe)
    }

    /** Catalogue pour la page : nom, description, aperçu, prix du pays de l'utilisateur, possédé ou non. */
    suspend fun boutique(): String {
        val cat = catalogue()
        val c = connecte()
        if (c != null && cat.isNotEmpty()) {
            runCatching { rafraichir(c) }
            val r = c.queryProductDetails(QueryProductDetailsParams.newBuilder().setProductList(cat.map {
                QueryProductDetailsParams.Product.newBuilder().setProductId(it.optString("produit")).setProductType(BillingClient.ProductType.INAPP).build()
            }).build())
            details = (r.productDetailsList ?: emptyList()).associateBy { it.productId }
        }
        val p = possedes
        return JSONObject().put("disponible", c != null).put("produits", JSONArray(cat.map { s ->
            JSONObject(s.toString()).put("possede", s.optString("id") in p)
                .put("prix", details[s.optString("produit")]?.oneTimePurchaseOfferDetails?.formattedPrice ?: "")
        })).toString()
    }

    suspend fun acheter(activite: Activity, id: String): String {
        val s = catalogue().firstOrNull { it.optString("id") == id } ?: return erreur("Skin inconnu.")
        val c = connecte() ?: return erreur("Google Play n’est pas joignable.")
        val d = details[s.optString("produit")] ?: run {
            val r = c.queryProductDetails(QueryProductDetailsParams.newBuilder().setProductList(listOf(
                QueryProductDetailsParams.Product.newBuilder().setProductId(s.optString("produit")).setProductType(BillingClient.ProductType.INAPP).build())).build())
            r.productDetailsList?.firstOrNull()
        } ?: return erreur("Ce skin n’est pas encore en vente.")
        val attente = CompletableDeferred<Pair<BillingResult, List<Purchase>?>>()
        attenteAchat = attente
        val lance = c.launchBillingFlow(activite, BillingFlowParams.newBuilder().setProductDetailsParamsList(listOf(
            BillingFlowParams.ProductDetailsParams.newBuilder().setProductDetails(d).build())).build())
        if (lance.responseCode != BillingClient.BillingResponseCode.OK && lance.responseCode != BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED) {
            attenteAchat = null
            return erreur("Achat impossible pour l’instant.")
        }
        if (lance.responseCode == BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED) { rafraichir(c); return ok(id) }
        val (r, achats) = attente.await()
        return when (r.responseCode) {
            BillingClient.BillingResponseCode.OK -> {
                achats?.forEach { traiter(c, it) }
                rafraichir(c)
                if (id in possedes) ok(id)
                else JSONObject().put("enAttente", true).toString()     // paiement en attente (espèces, virement…)
            }
            BillingClient.BillingResponseCode.ITEM_ALREADY_OWNED -> { rafraichir(c); ok(id) }
            BillingClient.BillingResponseCode.USER_CANCELED -> JSONObject().put("annule", true).toString()
            else -> erreur("Achat non abouti.")
        }
    }

    private fun ok(id: String) = JSONObject().put("ok", true).put("id", id).toString()
    private fun erreur(t: String) = JSONObject().put("erreur", t).toString()
}
