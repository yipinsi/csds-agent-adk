# Question and Answer Query
QUESTION_ANSWER_QUERY = """
query questionsAnswers($itemId: String!, $startindex: Int, $pagesize: Int) {
  questionsAnswers(itemId: $itemId, startindex: $startindex, pagesize: $pagesize) {
    TotalResults
    Includes {
      Answers {
        AnswerId
        Answer {
          Id
          AnswerText
          __typename
        }
        __typename
      }
      AnswersOrder
      __typename
    }
    Limit
    Offset
    Results {
      AnswerIds
      QuestionSummary
      SubmissionTime
      UserNickname
      __typename
    }
    __typename
  }
}
"""

# Fulfilment Query
FULFILMENT_QUERY = """
query productClientOnlyProduct($storeId: String, $zipCode: String,$quantity: Int, $itemId: String!) {
  product(
    itemId: $itemId
  ){
    identifiers {
        storeSkuNumber
    }
    fulfillment(storeId: $storeId, zipCode: $zipCode, quantity: $quantity) {
      backordered
      fulfillmentOptions {
        type
        services {
          type
          deliveryTimeline
          deliveryDates {
            startDate
            endDate
            __typename
          }
          deliveryCharge
          dynamicEta {
            hours
            minutes
            __typename
          }
          hasFreeShipping
          freeDeliveryThreshold
          locations {
            curbsidePickupFlag
            isBuyInStoreCheckNearBy
            distance
            inventory {
              isOutOfStock
              isInStock
              isLimitedQuantity
              isUnavailable
              quantity
              maxAllowedBopisQty
              minAllowedBopisQty
              __typename
            }
            isAnchor
            locationId
            state
            storeName
            storePhone
            type
            storeTimeZone
            __typename
          }
          totalCharge
          optimalFulfillment
          hasSameDayCarDelivery
          __typename
        }
        fulfillable
        __typename
      }
      anchorStoreStatus
      anchorStoreStatusType
      backorderedShipDate
      bossExcludedShipStates
      excludedShipStates
      seasonStatusEligible
      onlineStoreStatus
      onlineStoreStatusType
      fallbackMode
      sthExcludedShipState
      bossExcludedShipState
      inStoreAssemblyEligible
      bodfsAssemblyEligible
      __typename
    }

  }
}
"""

### Product information
PRODUCT_INFO_QUERY = """
query productInfo($itemId: String!, $dataSource: String, $loyaltyMembershipInput: LoyaltyMembershipInput) {
    product(itemId: $itemId, dataSource: $dataSource, loyaltyMembershipInput: $loyaltyMembershipInput) {
      identifiers {
        skuClassification
        productType
        storeSkuNumber
        brandName
        productLabel
        itemId
        isSuperSku
        parentId
        canonicalUrl
        sampleId
        modelNumber
        specialOrderSku
        __typename
      }
      dataSources
      availabilityType {
        type
        discontinued
        status
        buyable
        __typename
      }
      itemId
      dataSource
      seoDescription
      __typename
    }
  }
"""


## Product Price
PRODUCT_PRICE_QUERY = """
query productPrice($storeId: String, $itemId: String!, $dataSource: String, $loyaltyMembershipInput: 
LoyaltyMembershipInput, $skipSubscribeAndSave: Boolean = false) {
    product(itemId: $itemId, dataSource: $dataSource, loyaltyMembershipInput: $loyaltyMembershipInput) {
      pricing(storeId: $storeId) {
        value
        unitOfMeasure
        alternatePriceDisplay
        alternate {
          bulk {
            pricePerUnit
            thresholdQuantity
            value
            __typename
          }
          unit {
            caseUnitOfMeasure
            unitsOriginalPrice
            unitsPerCase
            value
            __typename
          }
          __typename
        }
        original
        mapAboveOriginalPrice
        message
        preferredPriceFlag
        promotion {
          type
          description {
            shortDesc
            longDesc
            __typename
          }
          dollarOff
          percentageOff
          savingsCenter
          savingsCenterPromos
          specialBuySavings
          specialBuyDollarOff
          specialBuyPercentageOff
          dates {
            start
            end
            __typename
          }
          promotionTag
          experienceTag
          subExperienceTag
          __typename
        }
        specialBuy
        conditionalPromotions {
          dates {
            start
            end
            __typename
          }
          description {
            shortDesc
            longDesc
            __typename
          }
          experienceTag
          subExperienceTag
          eligibilityCriteria {
            itemGroup
            minPurchaseAmount
            minPurchaseQuantity
            relatedSkusCount
            omsSkus
            __typename
          }
          reward {
            tiers {
              minPurchaseAmount
              minPurchaseQuantity
              rewardPercent
              rewardAmountPerOrder
              rewardAmountPerItem
              rewardFixedPrice
              maxAllowedRewardAmount
              maxPurchaseQuantity
              __typename
            }
            __typename
          }
          nvalues
          brandRefinementId
          __typename
        }
        __typename
      }
      itemId
      subscription @skip(if: $skipSubscribeAndSave) {
        defaultfrequency @skip(if: $skipSubscribeAndSave)
        discountPercentage @skip(if: $skipSubscribeAndSave)
        subscriptionEnabled @skip(if: $skipSubscribeAndSave)
        __typename
      }
    }
  }
"""

## Product details and specs Query
PRODUCT_DETAILS_SPECS_QUERY = """
query productClientOnlyProduct($storeId: String, $zipCode: String, $itemId: String!, $dataSource: String, $loyaltyMembershipInput: LoyaltyMembershipInput, $skipSubscribeAndSave: Boolean = false, $skipSpecificationGroup: Boolean = false, $configId: String, $skipPaintDetails: Boolean = true, $skipInstallServices: Boolean = false, $skipKPF: Boolean = false) {
    product(itemId: $itemId, dataSource: $dataSource, loyaltyMembershipInput: $loyaltyMembershipInput) {
      identifiers {
        skuClassification
        productType
        storeSkuNumber
        brandName
        productLabel
        itemId
        isSuperSku
        parentId
        canonicalUrl
        sampleId
        modelNumber
        specialOrderSku
        toolRentalSkuNumber
        rentalCategory
        rentalSubCategory
        upc
        upcGtin13
        roomVOEnabled
      }
      dataSources
      availabilityType {
        type
        discontinued
        status
        buyable
      }
      itemId
      pricing(storeId: $storeId) {
        value
        unitOfMeasure
        alternatePriceDisplay
        alternate {
          bulk {
            pricePerUnit
            thresholdQuantity
            value
          }
          unit {
            caseUnitOfMeasure
            unitsOriginalPrice
            unitsPerCase
            value
          }
        }
        original
        mapAboveOriginalPrice
        message
        preferredPriceFlag
        promotion {
          type
          description {
            shortDesc
            longDesc
          }
          dollarOff
          percentageOff
          savingsCenter
          savingsCenterPromos
          specialBuySavings
          specialBuyDollarOff
          specialBuyPercentageOff
          dates {
            start
            end
          }
          promotionTag
          experienceTag
          subExperienceTag
        }
        specialBuy
        conditionalPromotions {
          dates {
            start
            end
          }
          description {
            shortDesc
            longDesc
          }
          experienceTag
          subExperienceTag
          eligibilityCriteria {
            itemGroup
            minPurchaseAmount
            minPurchaseQuantity
            relatedSkusCount
            omsSkus
          }
          reward {
            tiers {
              minPurchaseAmount
              minPurchaseQuantity
              rewardPercent
              rewardAmountPerOrder
              rewardAmountPerItem
              rewardFixedPrice
              maxAllowedRewardAmount
              maxPurchaseQuantity
            }
          }
          nvalues
          brandRefinementId
        }
      }
      subscription @skip(if: $skipSubscribeAndSave) {
        defaultfrequency @skip(if: $skipSubscribeAndSave)
        discountPercentage @skip(if: $skipSubscribeAndSave)
        subscriptionEnabled @skip(if: $skipSubscribeAndSave)
      }
      details {
        description
        highlights
        descriptiveAttributes {
            name
            value
            bulleted
            sequence
        }
        additionalResources {
            infoAndGuides {
              name
              url
            }
            installationAndRentals {
              contentType
              name
              url
            }
            diyProjects {
              contentType
              name
              url
            }

        }
        collection {
          url
          collectionId
          name
        }
        installation {
          serviceType
          salientPoints
          howToBuy
          programCategory
          contactNumber
          leadGenUrl
        }
      }
      badges(storeId: $storeId) {
        label
        name
        color
        creativeImageUrl
        endDate
        message
        timerDuration
        timer {
          timeBombThreshold
          daysLeftThreshold
          dateDisplayThreshold
          message
        }
      }
      reviews {
        ratingsReviews {
          totalReviews
          averageRating
        }
      }
      dataSource
      specificationGroup @skip(if: $skipSpecificationGroup) {
        specifications {
          specName
          specValue
        }
        specTitle @skip(if: $skipSpecificationGroup)
      }
      paintDetails(storeId: $storeId, configId: $configId) @skip(if: $skipPaintDetails) {
        colorDisplayName @skip(if: $skipPaintDetails)
        colorType @skip(if: $skipPaintDetails)
      }
      favoriteDetail {
        count
      }
      installServices(storeId: $storeId, zipCode: $zipCode) @skip(if: $skipInstallServices) {
        scheduleAMeasure @skip(if: $skipInstallServices)
        gccCarpetDesignAndOrderEligible @skip(if: $skipInstallServices)
        installationSku
      }
      keyProductFeatures @skip(if: $skipKPF) {
        keyProductFeaturesItems {
          features {
            name
            refinementId
            refinementUrl
            value
          }
        }
      }
      sizeAndFitDetail {
        attributeGroups {
          attributes {
            attributeName
            dimensions
          }
          dimensionLabel
          productType
        }
      }
      seoDescription
    }
  }
"""

SERVICE_ADD_ONS_QUERY = """
query serviceAddOns($itemId: String!, $storeId: String!) {
 serviceAddOns(itemId: $itemId, storeId: $storeId) {
 attachLabor {
 installSkus {
    installSkuDepartmentNumber
    installSkuClass
    installSkuSubClass
 serviceType
 installSku
 eligibility {
    isInstallAvailable
    vendorNumber
    skuStatusCode
 }

 installRetailPrice {
 price
 __typename
 }
 doItForMe {
 priceIncludes {
 shortText
 longText
 __typename
 }
 installProcess {
 longText
 __typename
 }
 __typename
 }
 __typename
 }
 __typename
 }
 consultationDetails {
 virtualAssistanceFlag

 __typename
 }
 proReferrals {
 assemblyCategory
 serviceName
 available
 serviceIdentifier
 serviceDisplayName
 startingPrice
 __typename
 }
 installationDetails{
    virtualAssistanceFlag
    installationCategory
 }

 sellFurnishInstall {
    installationServiceType
    installationContactNumber
 dualPathSku
 installationProgramCategory
 __typename
 }
 __typename
 }
}
"""

# search agent product details
PRODUCT_CLIENT_ONLY_QUERY = """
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
} """

# search agent product information
PRODUCT_INFO_GRAPHQL_QUERY = """
query productClientOnlyProduct($storeId: String, $zipCode: String, $quantity: Int, $itemId: String!, $dataSource: String, $loyaltyMembershipInput: LoyaltyMembershipInput, $skipSubscribeAndSave: Boolean = false, $skipSpecificationGroup: Boolean = false, $configId: String, $skipPaintDetails: Boolean = true, $skipInstallServices: Boolean = true, $skipKPF: Boolean = false) {
    product(itemId: $itemId, dataSource: $dataSource, loyaltyMembershipInput: $loyaltyMembershipInput) {
      fulfillment(storeId: $storeId, zipCode: $zipCode, quantity: $quantity) {
        backordered
        fulfillmentOptions {
          type
          services {
            type
            deliveryTimeline
            deliveryDates {
              startDate
              endDate
              __typename
            }
            deliveryCharge
            dynamicEta {
              hours
              minutes
              __typename
            }
            hasFreeShipping
            freeDeliveryThreshold
            locations {
              curbsidePickupFlag
              isBuyInStoreCheckNearBy
              distance
              inventory {
                isOutOfStock
                isInStock
                isLimitedQuantity
                isUnavailable
                quantity
                maxAllowedBopisQty
                minAllowedBopisQty
                __typename
              }
              isAnchor
              locationId
              state
              storeName
              storePhone
              type
              storeTimeZone
              __typename
            }
            totalCharge
            optimalFulfillment
            hasSameDayCarDelivery
            __typename
          }
          fulfillable
          __typename
        }
        anchorStoreStatus
        anchorStoreStatusType
        backorderedShipDate
        bossExcludedShipStates
        excludedShipStates
        seasonStatusEligible
        onlineStoreStatus
        onlineStoreStatusType
        fallbackMode
        sthExcludedShipState
        bossExcludedShipState
        inStoreAssemblyEligible
        bodfsAssemblyEligible
        __typename
      }
      info {
        dotComColorEligible
        bathRenovation
        productSubType {
          name
          link
          __typename
        }
        movingCalculatorEligible
        forProfessionalUseOnly
        hidePrice
        ecoRebate
        quantityLimit
        sskMin
        sskMax
        unitOfMeasureCoverage
        wasMaxPriceRange
        wasMinPriceRange
        label
        globalCustomConfigurator {
          customButtonText
          customDescription
          customExperience
          customExperienceUrl
          customTitle
          __typename
        }
        categoryHierarchy
        hasSubscription
        isBuryProduct
        isSponsored
        isGenericProduct
        isLiveGoodsProduct
        sponsoredBeacon {
          onClickBeacon
          onViewBeacon
          __typename
        }
        sponsoredMetadata {
          campaignId
          placementId
          slotId
          __typename
        }
        returnable
        samplesAvailable
        customerSignal {
          previouslyPurchased
          __typename
        }
        productDepartmentId
        productDepartment
        augmentedReality
        swatches {
          isSelected
          itemId
          label
          swatchImgUrl
          url
          value
          __typename
        }
        totalNumberOfOptions
        paintBrand
        fiscalYear
        classNumber
        gccExperienceOmsId
        recommendationFlags {
          visualNavigation
          pipCollections
          packages
          ACC
          collections
          frequentlyBoughtTogether
          bundles
          __typename
        }
        minimumOrderQuantity
        projectCalculatorEligible
        subClassNumber
        isInStoreReturnMessageEligible
        protectionPlanSku
        eligibleProtectionPlanSkus
        hasServiceAddOns
        consultationType
        pipCalculator {
          coverageUnits
          display
          publisher
          toggle
          __typename
        }
        replacementOMSID
        __typename
      }
      identifiers {
        skuClassification
        productType
        storeSkuNumber
        brandName
        productLabel
        itemId
        isSuperSku
        parentId
        canonicalUrl
        sampleId
        modelNumber
        specialOrderSku
        toolRentalSkuNumber
        rentalCategory
        rentalSubCategory
        upc
        upcGtin13
        roomVOEnabled
        __typename
      }
      dataSources
      availabilityType {
        type
        discontinued
        status
        buyable
        __typename
      }
      itemId
      pricing(storeId: $storeId) {
        value
        unitOfMeasure
        alternatePriceDisplay
        alternate {
          bulk {
            pricePerUnit
            thresholdQuantity
            value
            __typename
          }
          unit {
            caseUnitOfMeasure
            unitsOriginalPrice
            unitsPerCase
            value
            __typename
          }
          __typename
        }
        original
        mapAboveOriginalPrice
        message
        preferredPriceFlag
        promotion {
          type
          description {
            shortDesc
            longDesc
            __typename
          }
          dollarOff
          percentageOff
          savingsCenter
          savingsCenterPromos
          specialBuySavings
          specialBuyDollarOff
          specialBuyPercentageOff
          dates {
            start
            end
            __typename
          }
          promotionTag
          experienceTag
          subExperienceTag
          __typename
        }
        specialBuy
        conditionalPromotions {
          dates {
            start
            end
            __typename
          }
          description {
            shortDesc
            longDesc
            __typename
          }
          experienceTag
          subExperienceTag
          eligibilityCriteria {
            itemGroup
            minPurchaseAmount
            minPurchaseQuantity
            relatedSkusCount
            omsSkus
            __typename
          }
          reward {
            tiers {
              minPurchaseAmount
              minPurchaseQuantity
              rewardPercent
              rewardAmountPerOrder
              rewardAmountPerItem
              rewardFixedPrice
              maxAllowedRewardAmount
              maxPurchaseQuantity
              __typename
            }
            __typename
          }
          nvalues
          brandRefinementId
          __typename
        }
        __typename
      }
      subscription @skip(if: $skipSubscribeAndSave) {
        defaultfrequency @skip(if: $skipSubscribeAndSave)
        discountPercentage @skip(if: $skipSubscribeAndSave)
        subscriptionEnabled @skip(if: $skipSubscribeAndSave)
        __typename
      }
      details {
        description
        highlights
        descriptiveAttributes {
            name
            value
            bulleted
            sequence
            __typename
        }
        additionalResources {
            infoAndGuides {
              name
              url
              __typename
            }
            installationAndRentals {
              contentType
              name
              url
              __typename
            }
            diyProjects {
              contentType
              name
              url
              __typename
            }
            __typename
        }
        collection {
          url
          collectionId
          name
          __typename
        }
        installation {
          leadGenUrl
          __typename
        }
        __typename
      }
      badges(storeId: $storeId) {
        label
        name
        color
        creativeImageUrl
        endDate
        message
        timerDuration
        timer {
          timeBombThreshold
          daysLeftThreshold
          dateDisplayThreshold
          message
          __typename
        }
        __typename
      }
      reviews {
        ratingsReviews {
          totalReviews
          averageRating
          __typename
        }
        __typename
      }
      dataSource
      specificationGroup @skip(if: $skipSpecificationGroup) {
        specifications {
          specName
          specValue
          __typename
        }
        specTitle @skip(if: $skipSpecificationGroup)
        __typename
      }
      paintDetails(storeId: $storeId, configId: $configId) @skip(if: $skipPaintDetails) {
        colorDisplayName @skip(if: $skipPaintDetails)
        colorType @skip(if: $skipPaintDetails)
        __typename
      }
      favoriteDetail {
        count
        __typename
      }
      installServices(storeId: $storeId, zipCode: $zipCode) @skip(if: $skipInstallServices) {
        scheduleAMeasure @skip(if: $skipInstallServices)
        gccCarpetDesignAndOrderEligible @skip(if: $skipInstallServices)
        __typename
      }
      keyProductFeatures @skip(if: $skipKPF) {
        keyProductFeaturesItems {
          features {
            name
            refinementId
            refinementUrl
            value
            __typename
          }
          __typename
        }
        __typename
      }
      sizeAndFitDetail {
        attributeGroups {
          attributes {
            attributeName
            dimensions
            __typename
          }
          dimensionLabel
          productType
          __typename
        }
        __typename
      }
      seoDescription
      __typename
    }
  }
  """


PRODUCT_INFO_GRAPHQL_QUERY_v2 = """
query productClientOnlyProduct($storeId: String, $zipCode: String, $quantity: Int, $itemIds: [String!]!, $dataSource: String, $loyaltyMembershipInput: LoyaltyMembershipInput, $skipSubscribeAndSave: Boolean = false, $skipFavoriteCount: Boolean = false, $configId: String, $skipPaintDetails: Boolean = true, $skipSpecificationGroup: Boolean = false, $skipInstallServices: Boolean = true, $skipKPF: Boolean = false) {
  products(
    itemIds: $itemIds
    dataSource: $dataSource
    loyaltyMembershipInput: $loyaltyMembershipInput
  ) {
    fulfillment(storeId: $storeId, zipCode: $zipCode, quantity: $quantity) {
      backordered
      fulfillmentOptions {
        type
        services {
          type
          deliveryTimeline
          deliveryDates {
            startDate
            endDate
            __typename
          }
          deliveryCharge
          dynamicEta {
            hours
            minutes
            __typename
          }
          hasFreeShipping
          freeDeliveryThreshold
          locations {
            curbsidePickupFlag
            isBuyInStoreCheckNearBy
            distance
            inventory {
              isOutOfStock
              isInStock
              isLimitedQuantity
              isUnavailable
              quantity
              maxAllowedBopisQty
              minAllowedBopisQty
              __typename
            }
            isAnchor
            locationId
            state
            storeName
            storePhone
            type
            storeTimeZone
            __typename
          }
          totalCharge
          optimalFulfillment
          hasSameDayCarDelivery
          __typename
        }
        fulfillable
        __typename
      }
      anchorStoreStatus
      anchorStoreStatusType
      backorderedShipDate
      bossExcludedShipStates
      excludedShipStates
      seasonStatusEligible
      onlineStoreStatus
      onlineStoreStatusType
      fallbackMode
      sthExcludedShipState
      bossExcludedShipState
      inStoreAssemblyEligible
      bodfsAssemblyEligible
      __typename
    }
    info {
      dotComColorEligible
      bathRenovation
      productSubType {
        name
        link
        __typename
      }
      movingCalculatorEligible
      hidePrice
      ecoRebate
      quantityLimit
      sskMin
      sskMax
      unitOfMeasureCoverage
      wasMaxPriceRange
      wasMinPriceRange
      label
      categoryHierarchy
      hasSubscription
      isBuryProduct
      isSponsored
      isGenericProduct
      isLiveGoodsProduct
      sponsoredBeacon {
        onClickBeacon
        onViewBeacon
        onClickBeacons
        onViewBeacons
        __typename
      }
      sponsoredMetadata {
        campaignId
        placementId
        slotId
        sponsoredId
        trackSource
        __typename
      }
      globalCustomConfigurator {
        customExperience
        __typename
      }
      returnable
      samplesAvailable
      customerSignal {
        previouslyPurchased
        __typename
      }
      productDepartmentId
      productDepartment
      augmentedReality
      swatches {
        isSelected
        itemId
        label
        swatchImgUrl
        url
        value
        __typename
      }
      totalNumberOfOptions
      paintBrand
      fiscalYear
      classNumber
      gccExperienceOmsId
      recommendationFlags {
        visualNavigation
        pipCollections
        packages
        ACC
        collections
        frequentlyBoughtTogether
        bundles
        __typename
      }
      minimumOrderQuantity
      projectCalculatorEligible
      subClassNumber
      isInStoreReturnMessageEligible
      protectionPlanSku
      eligibleProtectionPlanSkus
      hasServiceAddOns
      consultationType
      pipCalculator {
        coverageUnits
        display
        publisher
        toggle
        __typename
      }
      replacementOMSID
      __typename
    }
    identifiers {
      skuClassification
      brandName
      productLabel
      productType
      itemId
      isSuperSku
      parentId
      canonicalUrl
      modelNumber
      storeSkuNumber
      upcGtin13
      roomVOEnabled
      __typename
    }
    dataSources
    itemId
    taxonomy {
      breadCrumbs {
        browseUrl
        creativeIconUrl
        deselectUrl
        dimensionName
        label
        refinementKey
        url
        __typename
      }
      brandLinkUrl
      __typename
    }
    pricing(storeId: $storeId) {
      value
      alternatePriceDisplay
      alternate {
        bulk {
          pricePerUnit
          thresholdQuantity
          value
          __typename
        }
        unit {
          caseUnitOfMeasure
          unitsOriginalPrice
          unitsPerCase
          value
          __typename
        }
        __typename
      }
      original
      mapAboveOriginalPrice
      message
      preferredPriceFlag
      promotion {
        type
        description {
          shortDesc
          longDesc
          __typename
        }
        dollarOff
        percentageOff
        savingsCenter
        savingsCenterPromos
        specialBuySavings
        specialBuyDollarOff
        specialBuyPercentageOff
        dates {
          start
          end
          __typename
        }
        promotionTag
        experienceTag
        subExperienceTag
        __typename
      }
      specialBuy
      unitOfMeasure
      conditionalPromotions {
        dates {
          start
          end
          __typename
        }
        description {
          shortDesc
          longDesc
          __typename
        }
        experienceTag
        subExperienceTag
        eligibilityCriteria {
          itemGroup
          minPurchaseAmount
          minPurchaseQuantity
          relatedSkusCount
          omsSkus
          __typename
        }
        reward {
          tiers {
            minPurchaseAmount
            minPurchaseQuantity
            rewardPercent
            rewardAmountPerOrder
            rewardAmountPerItem
            rewardFixedPrice
            maxAllowedRewardAmount
            maxPurchaseQuantity
            __typename
          }
          __typename
        }
        nvalues
        brandRefinementId
        __typename
      }
      __typename
    }
    subscription @skip(if: $skipSubscribeAndSave) {
      defaultfrequency
      discountPercentage
      subscriptionEnabled
      __typename
    }
    media {
      images {
        url
        type
        subType
        sizes
        altText
        __typename
      }
      video {
        link {
          text
          url
          __typename
        }
        shortDescription
        title
        type
        videoId
        videoStill
        url
        thumbnail
        longDescription
        uploadDate
        dateModified
        __typename
      }
      threeSixty {
        id
        url
        __typename
      }
      augmentedRealityLink {
        usdz
        image
        __typename
      }
      __typename
    }
    favoriteDetail @skip(if: $skipFavoriteCount) {
      count
      __typename
    }
    details {
      description
      highlights
      collection {
        url
        collectionId
        name
        __typename
      }
      installation {
        leadGenUrl
        __typename
      }
      __typename
    }
    badges(storeId: $storeId) {
      label
      name
      color
      creativeImageUrl
      endDate
      message
      timerDuration
      timer {
        timeBombThreshold
        daysLeftThreshold
        dateDisplayThreshold
        message
        __typename
      }
      __typename
    }
    reviews {
      ratingsReviews {
        totalReviews
        averageRating
        __typename
      }
      __typename
    }
    paintDetails(storeId: $storeId, configId: $configId) @skip(if: $skipPaintDetails) {
      colorDisplayName
      colorType
      __typename
    }
    availabilityType {
      discontinued
      status
      type
      buyable
      __typename
    }
    seo {
      seoKeywords
      seoDescription
      __typename
    }
    specificationGroup @skip(if: $skipSpecificationGroup) {
      specifications {
        specName
        specValue
        __typename
      }
      specTitle
      __typename
    }
    installServices(storeId: $storeId, zipCode: $zipCode) @skip(if: $skipInstallServices) {
      scheduleAMeasure
      gccCarpetDesignAndOrderEligible
      __typename
    }
    keyProductFeatures @skip(if: $skipKPF) {
      keyProductFeaturesItems {
        features {
          name
          refinementId
          refinementUrl
          value
          __typename
        }
        __typename
      }
      __typename
    }
    sizeAndFitDetail {
      attributeGroups {
        attributes {
          attributeName
          dimensions
          __typename
        }
        dimensionLabel
        productType
        __typename
      }
      __typename
    }
    dataSource
    seoDescription
    __typename
  }
}
"""

PARTS_SERVICES_QUERY = """
query getPartsServices($itemIds: String, $storeZip: String, $storeId: String) {
    getPartsServices(itemIds: [$itemIds], storeZip: $storeZip, storeId: $storeId) {
        product {
            itemId
            pricing {
                original
                value
            }
        addOns {
            description
            itemId
            configAttr
            category
            type
            message {
                name
                shortDescription
            }
            price
            installation
            twoStepInstallation
            termLength
            id
            quantity
            selected
        }
        identifiers {
            brandName
            productLabel
        }
        media {
            images {
                url
            }
        }
    }
}
}
"""

REVIEWS_SUMMARY_QUERY = """
query reviewSummary($itemId: String!) { 
   reviewSummary(itemId:$itemId,  modelName:"combined_review_summary") {
    reviews {
      summary
    }
    aspects
    model
  }
}
"""

RETURN_POLICY_QUERY = """
query productClientOnlyProduct($itemId: String!) {
    product(itemId: $itemId) {
      info {
        dotComColorEligible
        returnable
        samplesAvailable
        __typename
      }
      __typename
    }
  }
"""


APPLIANCE_FULFILMENT = """
query checkAvailability($itemIds: [String!]!, $zipCode: String!, $localStoreId: String!) {
     checkAvailability(itemIds: $itemIds    zipCode: $zipCode    localStoreId: $localStoreId) {
       fulfillmentOptions {
         fulfillable services {
           type        
           isDefault
           earliestAvailabilityDate
           locations {
             locationId          
             __typename
           }        
         deliveryAvailabilityDetail {
           status          
           itemId
           __typename        
        }        
       __typename
    }
  __typename
}
__typename
}
}
"""
