
/* ============================================================
   PIPELINE 07 - ENRIQUECIMIENTO COMERCIAL DE ARTÍCULOS

   INPUT:
       OINV / INV1 : Facturas de clientes
       ORIN / RIN1 : Notas de crédito
       OCRD        : Vendedor ACTUAL asignado al cliente
       OSLP        : Catálogo de vendedores

   PROCESS:
       1. Consultar facturas y notas de crédito de 24 meses.
       2. Excluir documentos anulados.
       3. Descontar las notas de crédito.
       4. Identificar el vendedor ACTUAL del cliente.
       5. Homologar nombres y correos de vendedores.
       6. Consolidar las ventas por artículo y cliente.

   OUTPUT:
       Una fila por combinación de artículo y cliente.

   IMPORTANTE:
       No filtra artículos infinitos ni stock.
       No limita los vendedores al Top 3 en SQL.
       El Top 3 se calculará posteriormente en Python.
   ============================================================ */


WITH VendedoresObjetivo AS (

    /* ========================================================
       1. HOMOLOGACIÓN DE VENDEDORES
       ======================================================== */

    SELECT *
    FROM (VALUES

        (1,  'Raul Gonzalez',    'raul.gonzalez@cerosa.com'),
        (8,  'Max Dreyfus',      'max.dreyfus@cerosa.com'),
        (13, 'Yesenia Quijano',  'yesenia.quijano@cerosa.com'),
        (14, 'Jorge Aldana',     'jorge.aldana@cerosa.com'),
        (15, 'Omar Moreno',      'omar.moreno@cerosa.com'),

        -- Oscar Valle: varios códigos homologados.
        (16, 'Oscar Valle',      'oscar.valle@cerosa.com'),
        (32, 'Oscar Valle',      'oscar.valle@cerosa.com'),
        (35, 'Oscar Valle',      'oscar.valle@cerosa.com'),
        (42, 'Oscar Valle',      'oscar.valle@cerosa.com'),

        (21, 'Gustavo Arias',    'gustavo.arias@cerosa.com'),
        (26, 'Karla Duran',     'karla.duran@cerosa.com'),
        (30, 'Liliana Martinez','liliana.martinez@cerosa.com'),
        (50, 'Nestor Escamilla','nestor.escamilla@cerosa.com'),
        (51, 'Oscar Ramos',     'oscar.ramos@cerosa.com'),
        (54, 'Pablo Zuleta',    'pablo.zuleta@cerosa.com'),

        -- Reasignaciones comerciales.
        (73, 'Christian Hoppe', 'christian.hoppe@cerosa.com'),
        (59, 'Christian Hoppe', 'christian.hoppe@cerosa.com'),

        (64, 'Daniel Flores',   'daniel.flores@cerosa.com')

    ) AS V(SlpCodeOrigen, Vendedor, Email)

),


/* ============================================================
   2. MOVIMIENTOS DE VENTA DE LOS ÚLTIMOS 24 MESES

   Facturas          = valores positivos
   Notas de crédito  = valores negativos

   Se excluyen documentos anulados.
   ============================================================ */

Ventas AS (

    /* ========================================================
       FACTURAS
       ======================================================== */

    SELECT

        T1.ItemCode AS codigo_articulo,

        T0.CardCode AS codigo_cliente,
        BP.CardName AS nombre_cliente,

        -- Vendedor ACTUAL asignado al cliente.
        BP.SlpCode AS slpcode_origen,

        T0.DocDate AS fecha_documento,

        T1.Quantity AS unidades,
        T1.LineTotal AS venta_usd

    FROM OINV T0

    INNER JOIN INV1 T1
        ON T0.DocEntry = T1.DocEntry

    INNER JOIN OCRD BP
        ON T0.CardCode = BP.CardCode

    WHERE
        T0.CANCELED = 'N'

        AND T0.DocDate >= DATEADD(
            MONTH, -24, CAST(GETDATE() AS DATE)
        )

        AND T0.DocDate <= CAST(GETDATE() AS DATE)

        AND T1.ItemCode IS NOT NULL
        AND T1.Quantity > 0
        AND T1.LineTotal > 0


    UNION ALL


    /* ========================================================
       NOTAS DE CRÉDITO
       ======================================================== */

    SELECT

        T1.ItemCode AS codigo_articulo,

        T0.CardCode AS codigo_cliente,
        BP.CardName AS nombre_cliente,

        -- También utilizamos el vendedor actual.
        BP.SlpCode AS slpcode_origen,

        T0.DocDate AS fecha_documento,

        -- Las devoluciones restan ventas.
        T1.Quantity * -1 AS unidades,
        T1.LineTotal * -1 AS venta_usd

    FROM ORIN T0

    INNER JOIN RIN1 T1
        ON T0.DocEntry = T1.DocEntry

    INNER JOIN OCRD BP
        ON T0.CardCode = BP.CardCode

    WHERE
        T0.CANCELED = 'N'

        AND T0.DocDate >= DATEADD(
            MONTH, -24, CAST(GETDATE() AS DATE)
        )

        AND T0.DocDate <= CAST(GETDATE() AS DATE)

        AND T1.ItemCode IS NOT NULL
        AND T1.Quantity > 0
        AND T1.LineTotal > 0

),


/* ============================================================
   3. ASIGNACIÓN COMERCIAL ACTUAL

   Se utiliza OCRD.SlpCode, no OINV.SlpCode.

   Esto permite atribuir las ventas históricas al vendedor
   que actualmente administra cada cliente.
   ============================================================ */

VentasConVendedor AS (

    SELECT

        V.codigo_articulo,

        V.codigo_cliente,
        V.nombre_cliente,

        V.slpcode_origen,

        COALESCE(
            VO.Vendedor,
            S.SlpName,
            'Sin vendedor asignado'
        ) AS vendedor,

        VO.Email AS email_vendedor,

        V.fecha_documento,

        V.unidades,
        V.venta_usd

    FROM Ventas V

    LEFT JOIN VendedoresObjetivo VO
        ON V.slpcode_origen = VO.SlpCodeOrigen

    LEFT JOIN OSLP S
        ON V.slpcode_origen = S.SlpCode

),


/* ============================================================
   4. CONSOLIDACIÓN POR ARTÍCULO Y CLIENTE

   Se suman todas las facturas y notas de crédito válidas
   para obtener la venta neta del período.

   Se conservan resultados positivos, cero o negativos.
   ============================================================ */

VentasCliente AS (

    SELECT

        codigo_articulo,

        codigo_cliente,
        nombre_cliente,

        slpcode_origen,
        vendedor,
        email_vendedor,

        CAST(
            SUM(unidades)
            AS DECIMAL(18,2)
        ) AS unidades_netas_24m,

        CAST(
            SUM(venta_usd)
            AS DECIMAL(18,2)
        ) AS venta_neta_usd_24m,

        MAX(
            CASE
                WHEN unidades > 0
                THEN fecha_documento
            END
        ) AS ultima_compra_cliente

    FROM VentasConVendedor

    GROUP BY

        codigo_articulo,

        codigo_cliente,
        nombre_cliente,

        slpcode_origen,
        vendedor,
        email_vendedor

)


/* ============================================================
   5. OUTPUT FINAL
   ============================================================ */

SELECT

    codigo_articulo,

    codigo_cliente,
    nombre_cliente,

    slpcode_origen,
    vendedor,
    email_vendedor,

    unidades_netas_24m,
    venta_neta_usd_24m,
    ultima_compra_cliente

FROM VentasCliente

ORDER BY

    codigo_articulo ASC,
    venta_neta_usd_24m DESC,
    codigo_cliente ASC;
