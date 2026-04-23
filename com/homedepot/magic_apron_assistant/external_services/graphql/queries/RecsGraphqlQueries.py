RECOMMENDATION_QUERY = """
    query($itemIds: [String!]!) {
        products(itemIds: $itemIds) {
            identifiers {
                itemId
                brandName
                productLabel
            }
            details {
                description
                highlights
            }
            specificationGroup {
                specifications {
                    specName
                    specValue
                }
            }
        }
    }
    """

POST_PROCESSING_QUERY = """
    query($itemIds: [String!]!) {
        products(itemIds: $itemIds) {
            identifiers {
                itemId
                brandName
                productLabel
            }
            media {
                images {
                    url
                    sizes
                    type
                    subType
                }
            }
            pricing {
                value
                alternatePriceDisplay
            }
        }
    }
"""

PRODUCT_CLIENT_ONLY_PRODUCT_QUERY = """
query productClientOnlyProduct($itemId: String!, $dataSource: String) {
    product(itemId: $itemId, dataSource: $dataSource) {
        info {
            recommendationFlags {
                ACC
                badges
                batItems
                bundles
                collections
                coordinatingItems
                featureBasedRecommendations
                frequentlyBoughtTogether
                packages
                pipCollections
                promotionalBundle
                reqItems
                visualNavigation
            }
        }
    }
}
"""

RECS_QUERY = """
query recs($storeId: String, $dataSource: String, $zipCode: String, $skipInstallServices: Boolean = true, $anchorId: String!, $apiName: String!,  $serviceType: String, $appId: String, $key: String, $maxResults: String) {
  recs(
    anchorId: $anchorId
    apiName: $apiName
    storeId: $storeId
    serviceType: $serviceType
    appId: $appId
    key: $key
    maxResults: $maxResults
  ) {
    metadata {
      title
      version
      modelName
      fallbackModelName
    }
    products {
      product(dataSource: $dataSource) {
        identifiers {
          itemId
          productLabel
          brandName
        }
        media {
          images {
            url
            type
            subType
            sizes
          }
        }
          installServices(storeId: $storeId, zipCode: $zipCode) @skip(if: $skipInstallServices) {
          scheduleAMeasure
          gccCarpetDesignAndOrderEligible
        }
        reviews {
          ratingsReviews {
            averageRating
            totalReviews
          }
        }
        pricing(storeId: $storeId) {
          original
          value
        }
       
      }
    }
  }
}
"""

FBR_QUERY = """
query fbr($storeId: String, $itemId: String!) {
  fbr(
    itemId: $itemId
    storeId: $storeId
  ) {
    recommendedProductSet
    fbrItems {
      product {
        dataSources
        identifiers {
          productLabel
          storeSkuNumber
          itemId
          brandName
        }
        media {
          images {
            url
            sizes
          }
        }
        reviews {
          ratingsReviews {
            averageRating
            totalReviews
          }
        }
        pricing(storeId: $storeId) {
          original
          value
        }
      }
    }
  }
}
"""

PACKAGES_QUERY = """
query packages($storeId: String,  $itemId: String, $packageId: String, $limit: Int) {
  packages(
    itemId: $itemId
    storeId: $storeId
    packageId: $packageId
    limit: $limit
  ) {
    metadata {
      packageId
      title
      brandName
      name
      packageCategory
    }
    products {
      identifiers {
        itemId
        productLabel
        brandName
      }
      media {
          images {
            url
            sizes
          }
        }
      pricing(storeId: $storeId) {
        original
        value
      }
      reviews {
        ratingsReviews {
          averageRating
          totalReviews
        }
      }
    }
  }
}
"""

SEMANTIC_PRODUCT_QUERY = """
query productClientOnlyProduct($storeId: String, $zipCode: String, $itemId: String!)  {
  product(
    itemId: $itemId
  ) {
    fulfillment(storeId: $storeId, zipCode: $zipCode) {
      backordered
    }
    identifiers {
      brandName
      productLabel
      productType
    }
    taxonomy {
      breadCrumbs {
        dimensionName
        label
      }
    }
    pricing(storeId: $storeId) {
      value
      original
    }
    media {
      images {
        url
      }
    }
    reviews {
      ratingsReviews {
        totalReviews
        averageRating
      }
    }
  }
}
"""

TAXONOMY_DETAILS = """query productClientOnlyProduct($itemId: String!) {
  product(
    itemId: $itemId
  ) {
    identifiers {
      productLabel
      omsThdSku
      modelNumber
      productType
      storeSkuNumber
      specialOrderSku
    }
    taxonomy {
      breadCrumbs {
        dimensionName
        label
      }
    }
    seoDescription
  }
}"""