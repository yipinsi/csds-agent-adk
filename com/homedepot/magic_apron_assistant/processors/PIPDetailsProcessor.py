import concurrent
import time
import logging
import json
from ast import literal_eval
from concurrent.futures import ThreadPoolExecutor
from langchain.agents import create_openai_tools_agent, AgentExecutor, create_tool_calling_agent
from langchain_core.tools import StructuredTool, tool
from pylatexenc.latex2text import LatexNodes2Text

from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.exceptions.external import IntentClassificationFailure
from com.homedepot.magic_apron_assistant.external_services.rest.search.SearchRetrievalDetails import \
    SearchRetrievalDetails

from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainAnnotationUtils import structured_tool_custom_async
from com.homedepot.magic_apron_assistant.utils.genai_utils.LangChainUtils import LangChainUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptLoader import PromptLoader
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncUtilTasks import AsyncUtilsTasks
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.processors.GenericDetailsProcessor import GenericDetailsProcessor
from com.homedepot.magic_apron_assistant.processors.RecommendationDataProcessor import RecommendationDataProcessor
from com.homedepot.magic_apron_assistant.processors.SearchProcessor import SearchProcessor
from com.homedepot.magic_apron_assistant.utils.common_utils.DataFormatUtils import DataFormatUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.PromptUtils import PromptUtils
from com.homedepot.magic_apron_assistant.utils.genai_utils.ModelLoaderUtils import ModelLoaderUtils
from com.homedepot.magic_apron_assistant.external_services.rest.search.IntentClassifierDetails import IntentClassifierDetails
from com.homedepot.magic_apron_assistant.services.QuestionReformulationService import QuestionReformulationService
from com.homedepot.magic_apron_assistant.constants.Constants import SUMMARIZED
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.external_services.graphql.queries.QnaGraphqlQueries import PRODUCT_DETAILS_SPECS_QUERY
from com.homedepot.magic_apron_assistant.constants.Constants import GM_EXPERIENCE_HEADERS

import asyncio
import re
from com.homedepot.magic_apron_assistant.validators.QuestionValidator import QuestionValidator
from com.homedepot.magic_apron_assistant.agents.common.configs import (
    TEMPERATURE,
    MAX_OUTPUT_TOKENS,
    TOP_P,
)

logger = logging.getLogger(__name__)

class PIPDetailsProcessor:
    @staticmethod
    async def generate_pip_details(validated_input_data, model_name, chat_history):
        """Asynchronously generate PIP details by running multiple classification tasks in parallel."""
        answer = ""
        display_info = []

        user_question = reform_question = validated_input_data.questionContext.userQuestion
        intent_type = ""

        try:
            oms_id = validated_input_data.questionContext.itemId
            store_id = validated_input_data.userContext.storeId
            zip_code = validated_input_data.userContext.zipCode

            # Fetch taxonomy details (Method must be called with arguments)
            taxonomy_data = await AsyncUtilsTasks.run_async_task(
                RecommendationDataProcessor.get_product_taxonomy_details(oms_id)
            )

            if not taxonomy_data or len(taxonomy_data) < 3:
                raise ValueError("Invalid product taxonomy details")

            product_taxonomy, description, product_label = taxonomy_data
            leaf_node_taxonomy = product_taxonomy.split(">")[-1] if ">" in product_taxonomy else None

            #  Reformulate user question (Method must be called with arguments)
            reform_question = await AsyncUtilsTasks.run_async_task(
                QuestionReformulationService.question_reformulation_request(
                    model_name, user_question, chat_history, product_taxonomy, product_label, description, service_name='PIP'
                )
            )

            # Check for out of scope questions
            out_of_scope = QuestionValidator.is_out_of_scope(reform_question)
            if out_of_scope:
                # Format output and skip to finally block:
                # Degraded experience with 200 status
                answer, display_info = out_of_scope, {}
                return answer, display_info, reform_question, intent_type

            logger.info(f"********* Original user question: {user_question} | Reformulated Question: {reform_question} | Model name: {model_name}")

            #  Load model (Moved to thread to prevent event loop blocking)
            model_name_override = RequestContext.get_effective_model_name()
            if RequestContext.get_model_override_name():
                logger.info(f"{LangChainUtils.get_function_name(1)}|{RequestContext.get_request_id()}|Overriding model name from {model_name} to {model_name_override}")
            model = await asyncio.to_thread(ModelLoaderUtils.load_model, model_name_override, TEMPERATURE, MAX_OUTPUT_TOKENS, TOP_P)

            #  Get intent classification (Method must be called with arguments)
            intent_classification_str = await AsyncUtilsTasks.run_async_task(
                            IntentClassifierDetails.get_intent_classification(validated_input_data, reform_question)
            )

            logger.info(f"intent_type ********* {intent_classification_str} for question: {reform_question}")

            if intent_classification_str is None or intent_classification_str == "":
                raise IntentClassificationFailure("Failed to fetch intent classification, Intent classification is None. for PIP")

            try:
                question_classification = literal_eval(intent_classification_str)
                logger.info(f"PIP Intent Classification: {question_classification}")
            except Exception as e:
                logger.exception(ExceptionHandlingUtils.format_traceback(e,"Failed to parse intent classification from question classification service for PIP: "))
                raise IntentClassificationFailure(f"Failed to parse intent classification from question classification service for PIP: {str(e)}")
            #  Define async tasks dynamically with correct function calls
            tasks = {}
            if 'Product Information' in question_classification:
                tasks["Product Information"] = AsyncUtilsTasks.run_async_task(
                    PIPDetailsProcessor.get_product_information(
                        reform_question, user_question, oms_id, store_id, zip_code, product_taxonomy,
                        description, product_label, leaf_node_taxonomy, model, model_name_override
                    )
                )

            if 'Product Search' in question_classification or 'Product Recommendation' in question_classification:
                tasks["Best Match Results"] = AsyncUtilsTasks.run_async_task(
                    PIPDetailsProcessor.get_best_match_results(
                        reform_question, user_question, oms_id, store_id, zip_code, product_taxonomy,
                        description, product_label, leaf_node_taxonomy, model, model_name_override
                    )
                )

                tasks["Search Recommendations"] = AsyncUtilsTasks.run_async_task(
                    PIPDetailsProcessor.run_search_container_recs(reform_question, user_question,
                        question_classification, oms_id, store_id, zip_code, product_taxonomy,
                        description, product_label, leaf_node_taxonomy, model, model_name_override
                    )
                )

            if 'Project Completion Guide' in question_classification:
                project_guide_input = {"reform_question": str(reform_question), "user_question": user_question, "oms_id": str(oms_id)}
                tasks["Project Completion Guide"] = AsyncUtilsTasks.run_async_task(
                    GenericDetailsProcessor.get_PIP_product_guide_details(model_name_override, project_guide_input)
                )

            if 'Generic' in question_classification:
                generic_prompt_input = {"Question": reform_question}
                tasks["Generic"] = AsyncUtilsTasks.run_async_task(
                    GenericDetailsProcessor.get_generic_details(model, model_name_override, generic_prompt_input)
                )

            # Execute all tasks in parallel
            task_results = await AsyncUtilsTasks.run_async_tasks(list(tasks.values()))

            #  Map function results to dynamically extracted task keys
            results = {key: value for key, value in zip(tasks.keys(), task_results)}

            # Ensure `Search Recommendations` is structured correctly
            best_match_result = results.get('Best Match Results', {}).get('best_match', [])
            search_recommendations = results.get('Search Recommendations')


            if not isinstance(search_recommendations, dict):
                search_recommendations = {"display_info": []}
            search_recommendations["display_info"].insert(0, best_match_result)
            results['Search Recommendations'] = search_recommendations
            # Generate final answer asynchronously
            answer, display_info = await PIPDetailsProcessor.generate_final_answer(results, reform_question, model,
                                                                             model_name_override)
            
            if question_classification:
                intent_type = ",".join(question_classification.keys())
            else:
                intent_type = ""
            return answer, display_info, reform_question, intent_type

        except IntentClassificationFailure as e:
            logger.exception(ExceptionHandlingUtils.format_traceback(e, "Error in generate_pip_details"))
            raise
        except MagicApronException as e:
            logger.exception(ExceptionHandlingUtils.format_traceback(e, "Error in generate_pip_details"))
            raise
        except Exception as e:
            logger.exception(ExceptionHandlingUtils.format_traceback(e, "Error in generate_pip_details"))
            return answer, display_info, reform_question, intent_type



    @staticmethod
    async def get_product_information(reform_question, user_question, oms_id, store_id, zip_code, product_taxonomy, description,
                                       product_label, leaf_node_taxonomy, model, model_name):
        """
        Processes the question  to get results for Product 'Question and Answer'.

        Args:
            reform_question (str): The user's query in reformulated form.
            user_question (str): The user's question.
            oms_id (str): The product's OMS ID.
            store_id (str): The store ID.
            zip_code (str): The store's ZIP code.
            product_taxonomy (str): The product taxonomy.
            description (str): The product description.
            product_label (str): The product label.
            leaf_node_taxonomy (str): The product's leaf node taxonomy.
            model (object): The loaded model.
            model_name (str): The model name.

        Returns:
            dict: A dictionary containing both the question and answer results and best match results.
        """
        start_time = time.time()
        results = await RecommendationDataProcessor.answer_product_project_generic(reform_question,
            user_question, oms_id, store_id, zip_code, product_taxonomy,
            description, product_label, model, model_name
        )
        results = {
            'Question_answer': results,
        }
        response_latencies = (time.time() - start_time)
        logger.info(f"get_product_information in PIPDetailsProcessor :::: {response_latencies}")
        return results

    @staticmethod
    @TracingUtils.traced_process("app.pip_details_processor.get_best_match")
    async def get_best_match_results(reform_question, user_question, oms_id, store_id, zip_code, product_taxonomy, description,
                               product_label, leaf_node_taxonomy, model, model_name):
        """
        Processes the question in parallel to get results for both 'Question and Answer' and 'Best Match' classifications.

        Args:
            reform_question (str): The user's query in reformulated form.
            user_question (str): The user's question.
            oms_id (str): The product's OMS ID.
            store_id (str): The store ID.
            zip_code (str): The store's ZIP code.
            product_taxonomy (str): The product taxonomy.
            description (str): The product description.
            product_label (str): The product label.
            leaf_node_taxonomy (str): The product's leaf node taxonomy.
            model (object): The loaded model.
            model_name (str): The model name.

        Returns:
            dict: A dictionary containing both the question and answer results and best match results.
        """
        results, best_result_text = await PIPDetailsProcessor.handle_classified_question(reform_question, user_question,
                                  [ "Best Match"], oms_id, store_id, zip_code, product_taxonomy,
                                  description, product_label, leaf_node_taxonomy, model, model_name)
        final_results = {
            'best_match': results,
            'best_match_text': best_result_text,
        }
        return final_results


    @staticmethod
    async def handle_classified_question(reform_question, user_question, classifications, oms_id, store_id, zip_code, product_taxonomy,
                                   description, product_label, leaf_node_taxonomy, model, model_name):
        """
        Handles a classified user_question by calling the appropriate function based on the classification.

        Args:
            reform_question (str): The user's query in reformulated form.
            user_question (str): The user's question.
            classifications (list): A list of classifications for the reform_question.
            oms_id (str): The product's OMS ID.
            store_id (str): The store ID.
            zip_code (str): The store's ZIP code.
            product_taxonomy (str): The product taxonomy.
            description (str): The product description.
            product_label (str): The product label.
            leaf_node_taxonomy (str): The product's leaf node taxonomy.
            model (object): The loaded LLM.
            model_name (str): The model name.

        Returns:
            dict: A dictionary containing the results from the appropriate function(s).
        """
        results = None
        best_result_text = None
        if "Product Question and Answer" in classifications:
            qna_start_time = time.time()
            results = await RecommendationDataProcessor.answer_product_project_generic(
                reform_question, user_question, oms_id, store_id, zip_code, product_taxonomy, description,
                product_label, model, model_name
            )

            if DataFormatUtils.contains_latex(results, model_name):
                results = LatexNodes2Text().latex_to_text(results)
            qna_latency_llm = (time.time() - qna_start_time)
            logger.info(f"qna_latency_llm :::: {qna_latency_llm}")

        if "Product Search" in classifications:
            search_start_time = time.time()
            prompt_input = {
                "Question": reform_question,
                "leaf_node_taxonomy": leaf_node_taxonomy,
                "product_label": product_label
            }
            prompt_template = 'GENERATE_SEARCH_TERM'
            formated_question = await PromptUtils.process_prompt_with_model(model, prompt_input, await PromptLoader.get_prompt(prompt_template, model_name))
            try:
                formated_question = formated_question.replace("json", "").replace("```", "")
                if not formated_question or formated_question=='[]':
                    # results = []
                    filter_name = 'bestmatch'
                    results = await SearchProcessor.get_plp_search_details(prompt_input['Question'], filter_name, store_id,
                                                                     zip_code, semantic_product_retrieve=3)
                else:
                    formated_question = literal_eval(formated_question)
                    filter_name = formated_question[1]
                    formated_question = formated_question[0]
                    formated_question = formated_question.replace(' ', '%20')
                    logger.info(f"Search Query :::{formated_question} with Filter :::{filter_name}")
                    results = await SearchProcessor.get_plp_search_details(formated_question, filter_name, store_id, zip_code,
                                                                     semantic_product_retrieve=3)

                search_latency_llm = (time.time() - search_start_time)
                logger.info(f"Search_latency_llm :::: {search_latency_llm}")
            except Exception as e:
                # filter_name = 'bestmatch'
                # results = SearchProcessor.get_plp_search_details(prompt_input['Question'], filter_name, store_id,
                #                                                  zip_code, semantic_product_retrieve=3)
                logger.info("Error Getting PIP Search Details results from LLM: %s", e, exc_info=e)
                results = []

        if "Product Recommendation" in classifications:
            recs_start_time = time.time()
            results = await RecommendationDataProcessor.recommend_product(
                reform_question, oms_id, store_id, zip_code, product_taxonomy, description,
                product_label, model_name, model
            )
            recs_latency_llm = (time.time() - recs_start_time)
            logger.info(f"recs_latency_llm :::: {recs_latency_llm}")

        if "Best Match" in classifications:
            best_start_time = time.time()
            results, best_result_text = await PIPDetailsProcessor.best_match_answer(
                reform_question, oms_id, store_id, zip_code, product_taxonomy, description,
                product_label, model, model_name
            )
            best_match_latency = (time.time() - best_start_time)
            logger.info(f"best_match_latency :::: {best_match_latency}")

        return results, best_result_text


    @staticmethod
    async def best_match_answer(reform_question, oms_id, store_id, store_zip, product_taxonomy, description,
                          product_label, model, model_name):
        system_prompt = await PromptLoader.custom_bestmatch_prompt(oms_id, store_id, store_zip, product_taxonomy, description,
                                                product_label, model_name)
        answer_text = await PIPDetailsProcessor.best_match(oms_id, store_id, store_zip, reform_question, system_prompt,
                                                     model, model_name)
        answer = await PIPDetailsProcessor.best_match_output_format(answer_text,store_id,store_zip)
        return answer, answer_text

    @staticmethod
    @tool
    async def get_best_match_async(oms_id: str, store_id: str, zip_code: str, model_name: str):
        """Use this tool to recommend the BEST MATCHED PRODUCTS as per the user_question asked."""
        try:
            result = await PIPDetailsProcessor.get_recommendations(oms_id, store_id, zip_code)
            result = DataFormatUtils.transform_products_for_llm(result)
            pre_recommendation_prompt = await PromptLoader.get_prompt("PRE_RECOMMENDATION_PROMPT", model_name)
            post_recommendation_prompt = await PromptLoader.get_prompt("POS_RECOMMENDATION_PROMPT", model_name)
            return pre_recommendation_prompt, result, post_recommendation_prompt
        except Exception as e:
            logger.exception("Exception occurred in get_best_match_async %s", e, exc_info=True)
            return "We're unable to retrieve recommendations at this time. Please try again later."

    @staticmethod
    async def best_match(item_id, store_id, zip_code, reform_question, system_prompt, model, model_name):
        try:
            # tools = [PIPDetailsProcessor.get_best_match]
            tools = [PIPDetailsProcessor.get_best_match_async]

            model_callback = LangChainUtils.get_callback_from_model(model)

            if model_name.strip() == 'gpt-4o' or model_name.strip() == 'demo-gpt-4o':
                agent = create_openai_tools_agent(model, tools, system_prompt)
            else:
                agent = create_tool_calling_agent(model, tools, system_prompt)

            agent_executor = LangChainUtils.configure_agent_executor(
                            model=model,
                            agent=agent,
                            tools=tools,
                            callback_logger=model_callback,
                            run_name="pip_details_agent_executor",
                            caller_info=LangChainUtils.get_function_name(1),
                            verbose=False
                        )

            question = f'{reform_question}, "oms_id": {item_id}, "store_id": {store_id}, "store_zip": {zip_code}'
            answer = await agent_executor.ainvoke({"input": question})
            answer = answer["output"]
            return answer
        except Exception as e:
            logger.exception("Error in best_match in ProductQuestionAndAnswer: %s", e, exc_info=True)
            return "We're currently unable to locate the answer to your inquiry. Please try again later."


    @staticmethod
    async def best_match_output_format(llm_response,store_id,store_zip):
        best_match_omsids = PIPDetailsProcessor.extract_all_text(llm_response)
        if len(best_match_omsids) == 0:
            return None
        else:
            displays = await SearchRetrievalDetails.get_product_details("",best_match_omsids, store_id, store_zip)
            result = {
                "tab_name": "Best Match",
                "tab_type": "Best Recs",
                "tab_description": None,
                "product_details": displays["product_details"]
            }
            return result

    @staticmethod
    @TracingUtils.traced_process("app.pip_details_processor.generate_final_answer")
    async def generate_final_answer(output, reform_question, model, model_name):
        """
        Generates the final answer using the LLM.

        Args:
            output (dict): The processed output from previous steps.
            model (object): The loaded LLM.
            model_name (str): The name of the model.
            reform_question (str): The user's query in reformulated form.

        Returns:
            tuple: The final generated answer and display information.
        """
        answer = ""
        qna_answer = ""
        display_info = output.get('Search Recommendations', {}).get('display_info', [])

        # Check if 'Search Recommendations' exists and has 'display_info'
        if display_info and display_info != [[]]:
            # Ensure 'Generic' content is a string
            generic_content = output.get('Generic', '')
            if not isinstance(generic_content, str):
                generic_content = str(generic_content)  # Convert non-string values

            qna_answer += f"\n{generic_content}" if generic_content else ""

            # Ensure 'Product Information' is a dictionary
            product_info = output.get('Product Information', {})

            if not isinstance(product_info, dict):
                logger.warning(
                    f"'Product Information' expected dict but got {type(product_info)}. Converting to empty dict.")
                product_info = {}  # Default to empty dict if it's a string or other type

            # Safely extract 'Question_answer'
            product_qna = product_info.get('Question_answer', '') or ''
            qna_answer += f"\n{product_qna}" if product_qna else ""

            # Construct prompt input safely
            prompt_input = {
                "qna_result": qna_answer.strip(),
                "best_match_result": output.get('Best Match Results', {}).get('best_match', None),
                "search_result": output.get('Search Recommendations', {}).get('search_result', None),
                "other_recs_result": output.get('Search Recommendations', {}).get('other_recs_result', None),
                "user_question": reform_question
            }

            # Process LLM response
            prompt_template = "FINAL_ANSWER_PROMPT"
            final_llm_time = time.time()
            qna_answer = await PromptUtils.process_prompt_with_model(model, prompt_input, await PromptLoader.get_prompt(prompt_template, model_name))

            # Handle LaTeX conversion if needed
            if DataFormatUtils.contains_latex(qna_answer, model_name):
                qna_answer = LatexNodes2Text().latex_to_text(qna_answer)

            final_llm_latency = time.time() - final_llm_time
            logger.info(f"final_llm_latency :::: {final_llm_latency}")

        else:
            # Fallback cases if 'Search Recommendations' are missing
            generic_content = output.get('Generic', '')
            if not isinstance(generic_content, str):
                generic_content = str(generic_content)
            qna_answer += f"\n{generic_content}" if generic_content else ""

            product_info = output.get('Product Information', {})
            if not isinstance(product_info, dict):
                logger.warning(
                    f"'Product Information' expected dict but got {type(product_info)}. Converting to empty dict.")
                product_info = {}

            product_qna = product_info.get('Question_answer', '') or ''
            qna_answer += f"\n{product_qna}" if product_qna else ""

        # Append 'Project Completion Guide' if available
        project_guide = output.get('Project Completion Guide', '')
        if not isinstance(project_guide, str):
            project_guide = str(project_guide)

        qna_answer += f"\n{project_guide}" if project_guide else ""

        return qna_answer.strip(), output

    @staticmethod
    def extract_all_text(input_string):
        start_marker = "(%<"
        end_marker = ">%)"
        results = []

        start_pos = 0

        while True:
            # Find the next start marker
            start_pos = input_string.find(start_marker, start_pos)
            if start_pos == -1:
                break

            # Find the next end marker
            end_pos = input_string.find(end_marker, start_pos)
            if end_pos == -1:
                break

            # Extract the text between the markers
            start_pos += len(start_marker)
            extracted_text = input_string[start_pos:end_pos]
            results.append(extracted_text)

            # Update start_pos to search for the next occurrence
            start_pos = end_pos + len(end_marker)

        return results

    @staticmethod
    async def get_recommendations(oms_id, store_id, store_zip):
        """
        Fetches various types of recommendations based on recommendation flags and API calls in parallel.

        Args:
            oms_id (str): The OMS ID of the product.
            store_id (str): The store ID.
            store_zip (str): The store ZIP code.

        Returns:
            dict: A dictionary containing recommendations, or None if no recommendations are available.
        """
        try:
            recommendations = {}

            # Fetch recommendation flags asynchronously
            recommendation_flags = await RecommendationDataProcessor.get_recommendation_flags(oms_id, store_id, store_zip)
            if not recommendation_flags:
                return None

            # Define API mappings
            api_mappings = {
                'pip_alternatives': "pip_alternatives",
                'ACC': "irgaccessories",
                'ctl': "ctl",
                'batItems': "battery_collection",
                'collections': "irgcollection",
                'frequentlyBoughtTogether': "fbt_test",
                'pipCollections': "pipcollection",
                'visualNavigation': "visuallysimilar_1_0",
            }

            # Prepare async tasks with semaphore-based execution
            tasks = []
            task_names = []

            for flag, api_name in api_mappings.items():
                if recommendation_flags.get(flag):
                    tasks.append(
                        asyncio.create_task(RecommendationDataProcessor.call_api_by_recommendation_type(oms_id, store_id,
                                                                                                       store_zip, api_name))
                    )
                    task_names.append(api_name)

            # Special API calls (feature-based recommendations and packages)
            if recommendation_flags.get('featureBasedRecommendations'):
                tasks.append(
                    asyncio.create_task(RecommendationDataProcessor.call_fbr_api(oms_id, store_id,
                                                            store_zip)))
                task_names.append('featureBasedRecommendations')

            if recommendation_flags.get('packages'):
                tasks.append(
                    asyncio.create_task(RecommendationDataProcessor.call_packages_api(oms_id, store_id,
                                                  store_zip))
                )
                task_names.append('packages')

            # Default API calls (ensure they always run)
            tasks.append(
                asyncio.create_task(RecommendationDataProcessor.call_recs_api(oms_id, store_id, store_zip, "pip_alternatives",
                                                                              "pip_alternatives"))
            )
            task_names.append("pip_alternatives")

            tasks.append(
                asyncio.create_task(RecommendationDataProcessor.call_recs_api(oms_id, store_id, store_zip, "ctl", "ctl"))
            )
            task_names.append("ctl")

            # Execute all tasks concurrently with proper error handling
            task_results = await asyncio.gather(*tasks, return_exceptions=True)

            # Assign results to recommendations dictionary
            recommendations = {
                name: result if not isinstance(result, Exception) else None
                for name, result in zip(task_names, task_results)
            }

            # Log any errors
            for name, result in recommendations.items():
                if result is None:
                    logger.error(f"Error fetching recommendations for {name}")
            return recommendations

        except Exception as e:
            logger.exception(f"Error occurred while fetching recommendations: %s", e, exc_info=True)
            return None

    @staticmethod
    async def run_search_container_recs(reform_question, user_question, question_classification, oms_id, store_id, zip_code, product_taxonomy,
                                        description, product_label, leaf_node_taxonomy, model, model_name):
        """
        Processes the output and handles classified questions using asyncio with asyncio.to_thread() and semaphores.

        Args:
            reform_question (str): The user's query in reformulated form.
            user_question (str): The user's question.
            question_classification (dict): A dictionary of classifications and corresponding questions.
            oms_id (str): The product's OMS (order management system) ID.
            store_id (str): The store ID.
            zip_code (str): The store's ZIP code.
            product_taxonomy (str): The taxonomy classification of the product.
            description (str): The product description.
            product_label (str): The product label.
            leaf_node_taxonomy (str): The product's leaf node taxonomy.
            model (object): The loaded LLM.
            model_name (str): The model name.

        Returns:
            dict: A dictionary containing processed output.
        """
        output = {"display_info": []}

        # Use fetch_with_semaphore() to control parallel execution
        tasks = {
            classifications: asyncio.create_task(PIPDetailsProcessor.handle_classified_question(reform_question, user_question, classifications, oms_id, store_id, zip_code,
                product_taxonomy, description, product_label,
                leaf_node_taxonomy, model, model_name))
            for classifications, question in question_classification.items()
        }

        # Execute all tasks concurrently, handling exceptions properly
        results = await asyncio.gather(*tasks.values(), return_exceptions=True)

        #  Map results back to classifications
        for (classifications, result) in zip(tasks.keys(), results):
            if isinstance(result, Exception):
                logger.exception(f"Error processing {classifications}: {result}")
                continue

            display_info, result_text = result  # Ensure unpacking works correctly

            if "Product Search" in classifications:
                output['search_result'] = display_info

            if "Product Recommendation" in classifications:
                output['display_info'].extend(display_info)

        return output
