export type Selection = { run_id: string; op_id: string; qid?: string; root_id?: string }
export type TreeItem = {
  id: string
  title: string
  full_title?: string
  op_id: string
  runs: string[]
  children: TreeItem[]
}
export const same = (a: Selection, b: Selection) => a?.run_id === b.run_id && a?.op_id === b.op_id
